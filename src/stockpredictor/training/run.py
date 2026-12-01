"""Entrenamiento y evaluación walk-forward de Ridge y baselines (CV-8, ADR 0045).

Un run = un hash de configuración sobre un dataset (``dataset_hash``). Pasos:

1. Carga el dataset verificado (``read_dataset``) y reconstruye la tabla de fechas de decisión y el
   plan de folds de CV-6 (``walk_forward_splits`` con las cantidades firmadas). Para el calendario
   de sesiones usa el interim con el que se ensambló el dataset (se comprueban los hashes).
2. Por fold: el alfa se elige por ``inner_splits`` solo con el train, el preprocesador y el Ridge se
   ajustan solo con el train, y se predice el test. Las predicciones de **todos los folds se
   agrupan** (el N_eff por fold es 4 a h90 y 1 a h365, ADR 0042).
3. Evalúa en el mismo marco Ridge, los tres baselines transversales y los de serie temporal
   (media histórica expansiva, equiponderada, índice de precio) con ``evaluation/significance``.
4. Componente de mercado (media histórica expansiva del retorno mediano con
   ``label_end_date <= t``) y predicción absoluta compuesta ``pred_cs + mercado``, evaluada aparte.
5. Registra el run en ``experiments/``, cuenta el hash en el presupuesto de trials y, para la
   configuración principal, registra un challenger en ``models/`` con su preprocesador.

No abre el test final: las fechas reservadas no entran en ningún paso (``check_fold``) y
``final_test_opened_in_vertical_cut`` es falso. Todo resultado lleva "con sesgo de supervivencia".
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import yaml

from stockpredictor.dataset import assemble as asm
from stockpredictor.evaluation import metrics, significance
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_signed
from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.features.technical import TECHNICAL_FEATURES
from stockpredictor.interim import prices as ip
from stockpredictor.training import folds as fo
from stockpredictor.training import lightgbm as lgbm
from stockpredictor.training import ridge as rg
from stockpredictor.transform import target
from stockpredictor.transform.panel import sessions_table

CODE_VERSION = "cv8.1"
LGBM_ID = lgbm.CANDIDATE_ID
REPO_ROOT = Path(__file__).resolve().parents[3]
TRIALS_HEADER = (
    "date", "universe_id", "horizon_days", "config_hash", "candidate_id", "ablation",
    "dataset_hash", "git_commit", "run_dir",
)  # fmt: skip
ABLATIONS = (None, "robust_z", "no_close_only")
BASELINES = ("momentum_12_1", "reversal_1m", "low_vol_60")
SIGNAL_HEADER = [
    "| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |",
    "|---|---|---|---|---|---|---|---|---|",
]
RANK_COLS = tuple(f"{f}_rank" for f in TECHNICAL_FEATURES)


class TrialBudgetExceeded(RuntimeError):
    """Un hash de configuración nuevo superaría ``max_config_hashes_per_horizon``."""


class InputMismatch(RuntimeError):
    """El interim no es el del dataset (hash o sha256 distintos)."""


# ---------------------------------------------------------------- entradas


@dataclass(frozen=True)
class Inputs:
    df: pl.DataFrame
    manifest: dict[str, Any]
    sessions: pl.DataFrame
    decisions: pl.DataFrame


def load_inputs(dataset_dir: Path, interim_dir: Path) -> Inputs:
    """Dataset verificado + sesiones del interim con el que se ensambló."""
    df, manifest = asm.read_dataset(dataset_dir)
    inter = json.loads((interim_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    if inter["interim_hash"] != manifest["interim_hash"]:
        raise InputMismatch("interim_hash del dataset y del directorio interim no coinciden")
    if sha256_file(interim_dir / ip.PRICES_FILE) != manifest["prices_sha256"]:
        raise InputMismatch("prices_daily.parquet no coincide con el del dataset")
    prices_from = dt.date.fromisoformat(manifest["config"]["prices_from"])
    px = pl.read_parquet(interim_dir / ip.PRICES_FILE).filter(pl.col("date") >= prices_from)
    sessions = sessions_table(target.price_table(px))
    return Inputs(df, manifest, sessions, decision_table_from_dataset(df, sessions))


def decision_table_from_dataset(df: pl.DataFrame, sessions: pl.DataFrame) -> pl.DataFrame:
    """Tabla de fechas de decisión (``folds.decision_table``) desde el dataset: una fila por fecha.

    ``exit_si`` es la sesión de ``label_end_date`` en el calendario; nulo si la etiqueta no madura.
    """
    exit_map = sessions.select(
        pl.col("date").alias("label_end_date"), pl.col("si").alias("exit_si")
    )
    return (
        df.group_by("date")
        .agg(
            pl.col("si").first().cast(pl.Int64),
            pl.col("entry_date").first(),
            pl.col("label_end_date").first(),
            pl.col("label_available").first(),
        )
        .join(exit_map, on="label_end_date", how="left")
        .sort("date")
        .select(*fo.DECISION_COLUMNS, "label_available")
    )


# ---------------------------------------------------------------- configuración


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10,
            cwd=REPO_ROOT,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def candidate_spec(pre: dict[str, Any], candidate_id: str = "ridge_rank_8f") -> dict[str, Any]:
    for c in pre["vertical_cut"]["candidates"]:
        if c["id"] == candidate_id:
            return dict(c)
    raise KeyError(f"candidato no pre-registrado: {candidate_id}")


def row_mask(ablation: str | None) -> pl.Expr:
    """Filas de ajuste y evaluación. Principal: etiqueta madura, ``y_cs`` y fecha con >= 10
    elegibles (los nulos de features se imputan con la mediana del train). ``no_close_only``:
    ``usable_adj_only`` (casos completos sin precio ``close_only``)."""
    if ablation == "no_close_only":
        return pl.col("usable_adj_only")
    return pl.col("label_available") & pl.col("y_cs").is_not_null() & pl.col("date_ok")


def feature_columns(ablation: str | None) -> tuple[str, ...]:
    return tuple(TECHNICAL_FEATURES) if ablation == "robust_z" else RANK_COLS


def build_config(
    pre: dict[str, Any],
    val: dict[str, Any],
    horizon: int,
    dataset_hash: str,
    universe: str,
    ablation: str | None,
    candidate_id: str = "ridge_rank_8f",
) -> dict[str, Any]:
    """Configuración que define el modelo; su hash cuenta para el presupuesto de trials."""
    if ablation not in ABLATIONS:
        raise ValueError(f"ablación no pre-registrada: {ablation}")
    cand = candidate_spec(pre, candidate_id)
    params = fo.FoldParams.from_config(pre, val)
    return {
        "code_version": CODE_VERSION,
        "universe": universe,
        "horizon_days": horizon,
        "candidate_id": candidate_id,
        "ablation": ablation,
        "dataset_hash": dataset_hash,
        "model": cand["model"],
        "features": list(feature_columns(ablation)),
        "normalization": "robust_z" if ablation == "robust_z" else cand["normalization"],
        "imputation": cand["imputation"],
        "alpha_grid": list(cand["alpha_grid"]),
        "alpha_criterion": "mean_validation_rankic_inner_splits_tie_larger_alpha",
        "rows": "usable_adj_only"
        if ablation == "no_close_only"
        else "label_available&y_cs&date_ok",
        "target": "y_cs",
        "folds": {
            "min_train_years": params.min_train_years,
            "min_test_years": params.min_test_years,
            "step_months": params.step_months,
            "embargo_sessions": params.embargo_sessions,
            "final_test_years": params.final_test_years,
            "inner_n_splits": params.inner_n_splits,
        },
        "min_names_rankic": int(pre["min_names_per_date_rankic"]),
    }


def build_config_lgbm(
    pre: dict[str, Any],
    val: dict[str, Any],
    horizon: int,
    dataset_hash: str,
    universe: str,
    smoke: dict[str, Any],
) -> dict[str, Any]:
    """Configuración de la prueba de interfaz de LightGBM (CV-9): mismas filas, folds y features
    que el principal de Ridge; hiperparámetros FIJOS de ``configs/lightgbm_smoke.yaml``."""
    cand = candidate_spec(pre, LGBM_ID)
    params = fo.FoldParams.from_config(pre, val)
    return {
        "code_version": CODE_VERSION,
        "universe": universe,
        "horizon_days": horizon,
        "candidate_id": LGBM_ID,
        "ablation": None,
        "dataset_hash": dataset_hash,
        "model": cand["model"],
        "role": cand["role"],
        "features": list(feature_columns(None)),
        "normalization": "rank",
        "imputation": "none_native_nan",
        "hyperparameters": dict(smoke["params"]),
        "early_stopping": False,
        "rows": "label_available&y_cs&date_ok",
        "target": smoke["target"],
        "folds": {
            "min_train_years": params.min_train_years,
            "min_test_years": params.min_test_years,
            "step_months": params.step_months,
            "embargo_sessions": params.embargo_sessions,
            "final_test_years": params.final_test_years,
            "inner_n_splits": params.inner_n_splits,
        },
        "min_names_rankic": int(pre["min_names_per_date_rankic"]),
    }


def config_hash(cfg: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- presupuesto de trials


def read_trials(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def register_trial(path: Path, row: dict[str, Any], max_hashes: int) -> bool:
    """Anota un hash de configuración. Devuelve ``True`` si es nuevo.

    Un hash ya anotado para (universo, horizonte) no gasta presupuesto. Uno nuevo cuando ya hay
    ``max_hashes`` falla con ``TrialBudgetExceeded`` (``max_config_hashes_per_horizon``).
    """
    rows = read_trials(path)
    same = [
        r for r in rows
        if r["universe_id"] == row["universe_id"] and int(r["horizon_days"]) == row["horizon_days"]
    ]  # fmt: skip
    if any(r["config_hash"] == row["config_hash"] for r in same):
        return False
    if len({r["config_hash"] for r in same}) >= max_hashes:
        raise TrialBudgetExceeded(
            f"{row['universe_id']} h{row['horizon_days']}: ya hay {max_hashes} hashes de "
            "configuración evaluados; un hash nuevo exige un ADR que amplíe el presupuesto"
        )
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TRIALS_HEADER)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in TRIALS_HEADER})
    return True


# ---------------------------------------------------------------- walk-forward


def market_component(df: pl.DataFrame) -> pl.DataFrame:
    """Media histórica expansiva del retorno mediano a N días (``y_med``) con etiquetas maduras
    en ``t`` (``label_end_date <= t``; ADR 0029). Una fila por fecha: ``date, market``."""
    per_date = (
        df.group_by("date")
        .agg(pl.col("label_end_date").first(), pl.col("y_med").first())
        .sort("date")
    )
    b = metrics.expanding_mean_benchmark(
        per_date.select("date", "label_end_date", "y_med"), "y_med"
    )
    return b.select("date", pl.col("benchmark").alias("market"))


def walk_forward_predict(
    rows: pl.DataFrame,
    plan: fo.FoldPlan,
    columns: tuple[str, ...],
    alpha_grid: list[float],
    robust_z: bool,
    min_names: int,
) -> tuple[pl.DataFrame, list[dict[str, Any]]]:
    """Predicciones fuera de muestra de todos los folds (agrupadas) y registro por fold."""
    parts: list[pl.DataFrame] = []
    records: list[dict[str, Any]] = []
    for f in plan.folds:
        tr = f.rows(rows, "train")
        te = f.rows(rows, "test")
        alpha, scores = rg.select_alpha(
            tr, f.train, columns, alpha_grid, plan.params.inner_n_splits,
            plan.params.embargo_sessions, min_names, robust_z, plan,
        )  # fmt: skip
        fit = rg.fit_ridge(tr, columns, alpha, robust_z)
        pred = fit.predict(te)
        parts.append(te.with_columns(pred_cs=pl.Series(pred), fold=pl.lit(f.index)))
        records.append(
            {
                "fold": f.index,
                "alpha": alpha,
                "alpha_scores": {str(a): s for a, s in scores.items()},
                "n_train_rows": tr.height,
                "n_test_rows": te.height,
                "coef": [float(c) for c in fit.coef],
                "intercept": fit.intercept,
            }
        )
    return pl.concat(parts), records


# ---------------------------------------------------------------- evaluación


def _signal_report(
    panel: pl.DataFrame,
    signal: str,
    horizon: int,
    pre: dict[str, Any],
    n_perm: int,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    return significance.evaluate_signal(
        panel, signal, horizon,
        effect=float(pre["effect_of_interest_rankic"]),
        min_names=int(pre["min_names_per_date_rankic"]),
        survivorship_bias=True, n_perm=n_perm, n_boot=n_boot, seed=seed,
    )  # fmt: skip


def paired_difference(
    panel: pl.DataFrame, a: str, b: str, horizon: int, pre: dict[str, Any], n_boot: int, seed: int
) -> dict[str, Any]:
    """Diferencia de RankIC por fecha ``a - b`` sobre las filas donde ``b`` existe (mismo
    conjunto para ambas señales), con el contraste principal por submuestras no solapadas."""
    min_names = int(pre["min_names_per_date_rankic"])
    common = panel.filter(pl.col(b).is_not_null() & pl.col(a).is_not_null())
    ia = metrics.rank_ic_by_date(common, a, min_names).select(
        "date", "entry_date", "label_end_date", ia="ic"
    )
    ib = metrics.rank_ic_by_date(common, b, min_names).select("date", ib="ic")
    d = ia.join(ib, on="date").with_columns(ic=pl.col("ia") - pl.col("ib")).sort("date")
    if d.height < 3:
        return {"n_dates": d.height, "label": significance.LABEL_INCONCLUSIVE}
    sub = significance.subsample_test(d, horizon)
    boot = significance.block_bootstrap(
        d["ic"].to_numpy(), significance.block_length(d["date"], horizon), n_boot=n_boot, seed=seed
    )
    effect = float(pre["effect_of_interest_rankic"])
    mean = float(sub.get("mean_ic", float("nan")))
    p = float(sub.get("p_primary", float("nan")))
    mde = float(sub.get("mde_t", float("nan")))
    return {
        "a": a, "b": b, "n_dates": d.height, "mean_diff_all_dates": float(d["ic"].mean()),  # type: ignore[arg-type]
        "subsample": sub, "bootstrap": boot, "mde": mde,
        "label": significance.result_label(mean, p, mde, effect),
        "design_inconclusive": not (np.isfinite(mde) and mde <= effect),
        "tags": [significance.SURVIVORSHIP_TAG]
        + ([] if np.isfinite(mde) and mde <= effect else [significance.DESIGN_TAG]),
    }  # fmt: skip


def evaluate(
    panel: pl.DataFrame,
    horizon: int,
    pre: dict[str, Any],
    n_perm: int,
    n_boot: int,
    seed: int,
    confirmatory: bool = True,
) -> dict[str, Any]:
    """Evaluación del panel agrupado de test (todos los folds)."""
    signals = ("pred_cs", *BASELINES)
    out: dict[str, Any] = {"signals": {}, "signals_adj_only": {}, "confirmatory": {}}
    for s in signals:
        out["signals"][s] = _signal_report(panel, s, horizon, pre, n_perm, n_boot, seed)
    adj = panel.filter(pl.col("usable_adj_only"))  # diagnóstico "sin close_only" sin reajustar
    for s in signals:
        out["signals_adj_only"][s] = _signal_report(adj, s, horizon, pre, n_perm, n_boot, seed)
    for b in BASELINES if confirmatory else ():
        out["confirmatory"][f"pred_cs_vs_{b}"] = paired_difference(
            panel, "pred_cs", b, horizon, pre, n_boot, seed
        )
    mk = panel.filter(pl.col("market").is_not_null())
    out["absolute"] = {
        "composed_pred_abs": significance.evaluate_forecast(
            mk, "pred_abs", "market", horizon, n_boot=n_boot, seed=seed
        ),
        "expanding_historical_mean": {
            k: v
            for k, v in significance.evaluate_forecast(
                mk, "market", "market", horizon, n_boot=n_boot, seed=seed
            ).items()
            if not k.startswith("r2")
        },
        "equal_weighted": "sin información transversal: su pronóstico absoluto coincide con la "
        "media histórica expansiva; se distingue en CV-10 por retornos de cartera",
        "price_index": "no evaluado: el interim no trae la serie del índice (docs/limitaciones.md)",
    }
    return out


def fold_table(
    panel: pl.DataFrame,
    plan: fo.FoldPlan,
    horizon: int,
    records: list[dict[str, Any]],
    min_names: int,
) -> pl.DataFrame:
    """Tabla por fold (DESCRIPTIVA: N_eff 4 a h90 y 1 a h365; nada se interpreta por fold)."""
    pt = fo.plan_table(plan, horizon)
    rec = pl.DataFrame(
        [{"fold": r["fold"], "alpha": r.get("alpha"), "n_train_rows": r["n_train_rows"],
          "n_test_rows": r["n_test_rows"]} for r in records],
        schema_overrides={"alpha": pl.Float64},
    )  # fmt: skip
    ic = metrics.rank_ic_by_date(panel, "pred_cs", min_names).join(
        panel.group_by("date").agg(pl.col("fold").first()), on="date"
    )
    per = ic.group_by("fold").agg(mean_ic=pl.col("ic").mean(), n_dates_ic=pl.len())
    return pt.join(rec, on="fold").join(per, on="fold", how="left").sort("fold")


# ---------------------------------------------------------------- challenger


def register_challenger(
    models_root: Path,
    universe: str,
    horizon: int,
    rows: pl.DataFrame,
    plan: fo.FoldPlan,
    cfg: dict[str, Any],
    chash: str,
    inputs: Inputs,
    summary: dict[str, Any],
    now: dt.date,
) -> Path:
    """Ajusta con TODO el desarrollo (sin reserva) y registra un challenger con su preprocesador.

    No crea ``CHAMPION``: promover es decisión asistida (``docs/mlops.md``); "no promover" es el
    valor por defecto. El estado del preprocesador (medianas, alfa, coeficientes) va en JSON.
    """
    last = plan.folds[-1]
    dev_dates = pl.concat([last.train, last.test]).sort("date")
    train = rows.filter(pl.col("date").is_in(dev_dates["date"].implode()))
    columns = tuple(cfg["features"])
    robust_z = cfg["ablation"] == "robust_z"
    alpha, scores = rg.select_alpha(
        train, dev_dates, columns, cfg["alpha_grid"], plan.params.inner_n_splits,
        plan.params.embargo_sessions, cfg["min_names_rankic"], robust_z, plan,
    )  # fmt: skip
    fit = rg.fit_ridge(train, columns, alpha, robust_z)
    base = models_root / universe / f"h{horizon}"
    for prev in sorted(base.glob("v*/metadata.json")) if base.exists() else []:
        pm = json.loads(prev.read_text(encoding="utf8"))
        if pm.get("config_hash") == chash:  # mismo hash: ya registrado, no se duplica
            return prev.parent
    stamp = f"{now:%Y%m%d}"
    n = 1
    while (base / f"v{stamp}-{n}").exists():
        n += 1
    ver = f"v{stamp}-{n}"
    out = base / ver
    (out / "preprocessor").mkdir(parents=True)
    (out / "preprocessor" / "state.json").write_text(
        json.dumps(fit.preprocessor.to_dict(), indent=2, sort_keys=True), encoding="utf8"
    )
    (out / "model.json").write_text(json.dumps(fit.to_dict(), indent=2), encoding="utf8")
    meta = {
        "horizon_days": horizon,
        "universe_id": universe,
        "model_type": "ridge",
        "version": ver,
        "created_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "status": "challenger",
        "features": list(columns),
        "features_config_version": "configs/features.yaml (technical, ADR 0041)",
        "train_start": dev_dates["date"].min(),
        "train_end": dev_dates["date"].max(),
        "embargo_sessions": plan.params.embargo_sessions,
        "purge": "label_end_date",
        "dataset_version": inputs.manifest["dataset_hash"],
        "data_hash": inputs.manifest["dataset_hash"],
        "data_as_of": inputs.manifest["last_date"],
        "config_hash": chash,
        "config": cfg,
        "git_commit": _git_commit(),
        "alpha": alpha,
        "alpha_inner_scores": {str(a): s for a, s in scores.items()},
        "n_train_rows": train.height,
        "metrics": summary,
        "survivorship_label": significance.SURVIVORSHIP_TAG,
        "parent_version": None,
        "domain": {"universe": universe, "currency": "EUR", "calendar": "BME sessions"},
        "note": "challenger de la validación técnica; sin promoción (resultado no concluyente)",
    }
    (out / "metadata.json").write_text(
        json.dumps(meta, indent=2, default=str, sort_keys=True), encoding="utf8"
    )
    return out


# ---------------------------------------------------------------- orquestación


def _clean(x: Any) -> Any:
    """JSON-ificable: NaN a ``None``, fechas a texto."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_clean(v) for v in x]
    if isinstance(x, float) and not np.isfinite(x):
        return None
    if isinstance(x, np.floating | np.integer):
        return _clean(x.item())
    if isinstance(x, dt.date):
        return x.isoformat()
    return x


def _fmt(v: Any, nd: int = 4) -> str:
    return (
        ""
        if v is None or (isinstance(v, float) and not np.isfinite(v))
        else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))
    )


def render_report(res: dict[str, Any], meta: dict[str, Any]) -> str:
    h = meta["horizon_days"]
    lines = [
        (
            f"# CV-9: LightGBM (prueba de interfaz, hiperparámetros fijos), {meta['universe']} h{h}"
            if meta.get("candidate_id") == LGBM_ID
            else f"# CV-8: Ridge y baselines, {meta['universe']} h{h}"
            + (f" (ablación {meta['ablation']})" if meta["ablation"] else "")
        ),
        "",
        f"**{significance.SURVIVORSHIP_TAG}. {significance.DESIGN_TAG}** (MDE frente al efecto de "
        f"interés {meta['effect']}). Ningún resultado es una recomendación de inversión.",
        "",
        f"- Dataset `{meta['dataset_hash'][:16]}`, config `{meta['config_hash']}`, commit "
        f"`{meta['git_commit']}`, folds {meta['n_folds']}, N_eff por fold "
        f"{meta['n_eff_by_fold_summary']}.",
        "- La evaluación **agrupa las predicciones de todos los folds**; nada se interpreta "
        "por fold.",
        f"- Test final **no abierto**. Filas de test agrupadas: {meta['n_test_rows']}.",
        "",
        "## RankIC frente a `y_cs` (contraste principal: submuestras no solapadas)",
        "",
        *SIGNAL_HEADER,
    ]

    def sig_rows(block: dict[str, Any], tag: str) -> None:
        for name, r in block.items():
            sub = r.get("subsample", {})
            perm = r.get("permutation", {})
            note = "; ".join(r.get("tags", []))
            if r.get("leak_alarm"):
                note += "; ALARMA DE FUGA"
            if r.get("significant_negative"):
                note += "; significativo con signo contrario"
            lines.append(
                f"| {tag}{name} | {r.get('n_dates', '')} | {_fmt(sub.get('mean_ic'))} | "
                f"[{_fmt(sub.get('ci_low'))}, {_fmt(sub.get('ci_high'))}] | "
                f"{_fmt(sub.get('p_primary'))} | {_fmt(r.get('mde'))} | {r.get('label', '')} | "
                f"{_fmt(perm.get('p_sub_median'))} | {note} |"
            )

    sig_rows(res["signals"], "")
    lines += ["", "### Solo filas sin `close_only` (`usable_adj_only`, sin reajustar)", ""]
    lines += SIGNAL_HEADER
    sig_rows(res["signals_adj_only"], "")
    if res["confirmatory"]:
        lines += [
            "",
            "## Comparaciones confirmatorias: Ridge menos cada baseline (diferencia de RankIC)",
            "",
            "| comparación | fechas | diferencia media | IC 95 % | p principal | MDE | etiqueta |",
            "|---|---|---|---|---|---|---|",
        ]
    else:
        lines += [
            "",
            "## Comparaciones confirmatorias",
            "",
            "Ninguna: LightGBM es solo una prueba de interfaz y no es candidato (ADR 0038, 0046). "
            "Las filas de baselines de la tabla anterior se calculan sobre las mismas filas.",
        ]
    for name, r in res["confirmatory"].items():
        sub = r.get("subsample", {})
        lines.append(
            f"| {name} | {r.get('n_dates', '')} | {_fmt(sub.get('mean_ic'))} | "
            f"[{_fmt(sub.get('ci_low'))}, {_fmt(sub.get('ci_high'))}] | "
            f"{_fmt(sub.get('p_primary'))} | {_fmt(r.get('mde'))} | {r.get('label', '')} |"
        )
    ab = res["absolute"]
    lines += [
        "",
        "## Retorno absoluto (aparte): `pred_cs + media histórica expansiva` frente a la media",
        "",
        "| pronóstico | RMSE | MAE | R² fuera de muestra frente a la media |",
        "|---|---|---|---|",
    ]
    for k in ("composed_pred_abs", "expanding_historical_mean"):
        v = ab[k]
        lines.append(
            f"| {k} | {_fmt(v.get('rmse'), 5)} [{_fmt(v.get('rmse_ci_low'), 5)}, "
            f"{_fmt(v.get('rmse_ci_high'), 5)}] | {_fmt(v.get('mae'), 5)} | "
            f"{_fmt(v.get('r2_oos'))} [{_fmt(v.get('r2_oos_ci_low'))}, "
            f"{_fmt(v.get('r2_oos_ci_high'))}] |"
        )
    lines += [
        "",
        f"- Equiponderada: {ab['equal_weighted']}.",
        f"- Índice de precio: {ab['price_index']}.",
        "",
        "## Qué no se puede concluir",
        "",
        "- Con el MDE de este diseño, un RankIC por debajo del MDE no distingue señal de ruido, "
        "y el sesgo de supervivencia puede inflarlo; un valor positivo no es evidencia.",
        "- Los folds comparten ciclo de mercado; N_eff es bajo. Ver `docs/limitaciones.md`.",
        "",
    ]
    return "\n".join(lines)


def run_train_eval(
    dataset_dir: Path,
    interim_dir: Path,
    experiments_dir: Path,
    models_root: Path,
    horizon: int,
    ablation: str | None = None,
    universe: str = "ibex35",
    n_perm: int = 1000,
    n_boot: int = 2000,
    seed: int = significance.DEFAULT_SEED,
    register: bool = True,
    config_dir: Path = CONFIG_DIR,
    now: dt.date | None = None,
    candidate_id: str = "ridge_rank_8f",
) -> Path:
    """Un run completo. Devuelve la carpeta del run en ``experiments/``.

    ``candidate_id="lightgbm_fixed_smoke"`` (CV-9) ejecuta la prueba de interfaz de LightGBM con
    hiperparámetros fijos: mismo marco, un hash de configuración nuevo, sin challenger ni
    comparaciones confirmatorias.
    """
    pre = load_signed(config_dir)  # falla si no está firmado o hay nulos
    val = yaml.safe_load((config_dir / "validation.yaml").read_text(encoding="utf8"))
    if val.get("reserved_calendar", {}).get("opened"):
        raise RuntimeError("el test final figura como abierto: CV-8 no entrena en ese estado")
    inputs = load_inputs(dataset_dir, interim_dir)
    if inputs.manifest["horizon_days"] != horizon:
        raise InputMismatch("el dataset no es del horizonte pedido")
    now = now or dt.datetime.now(dt.UTC).date()
    is_lgbm = candidate_id == LGBM_ID
    if is_lgbm:
        if ablation is not None:
            raise ValueError("la prueba de LightGBM no tiene ablaciones pre-registradas")
        smoke = lgbm.load_smoke_config(config_dir)
        cfg = build_config_lgbm(pre, val, horizon, inputs.manifest["dataset_hash"], universe, smoke)
    else:
        cfg = build_config(pre, val, horizon, inputs.manifest["dataset_hash"], universe, ablation)
    chash = config_hash(cfg)
    label = LGBM_ID if is_lgbm else (ablation or "main")
    run_dir = (
        experiments_dir / f"{'cv9' if is_lgbm else 'cv8'}_{universe}_h{horizon}_{label}_{chash}"
    )
    is_new = register_trial(
        experiments_dir / "trials_log.csv",
        {
            "date": now.isoformat(), "universe_id": universe, "horizon_days": horizon,
            "config_hash": chash, "candidate_id": cfg["candidate_id"], "ablation": ablation or "",
            "dataset_hash": cfg["dataset_hash"], "git_commit": _git_commit() or "",
            "run_dir": run_dir.name,
        },
        int(pre["vertical_cut"]["max_config_hashes_per_horizon"]),
    )  # fmt: skip

    params = fo.FoldParams.from_config(pre, val)
    plan = fo.walk_forward_splits(inputs.decisions, inputs.sessions, params)
    columns = tuple(cfg["features"])
    mask = row_mask(ablation)
    df = inputs.df.join(market_component(inputs.df), on="date", how="left")
    rows = df.filter(mask)
    min_names = int(cfg["min_names_rankic"])
    robust_z = ablation == "robust_z"
    if is_lgbm:
        panel, records = lgbm.walk_forward_predict_lgbm(rows, plan, columns, cfg["hyperparameters"])
    else:
        panel, records = walk_forward_predict(
            rows, plan, columns, cfg["alpha_grid"], robust_z, min_names
        )
    panel = panel.with_columns(pred_abs=pl.col("pred_cs") + pl.col("market"))
    res = evaluate(panel, horizon, pre, n_perm, n_boot, seed, confirmatory=not is_lgbm)
    ftab = fold_table(panel, plan, horizon, records, min_names)
    ptab = fo.plan_table(plan, horizon)

    summary = {
        "rankic_subsample_mean": res["signals"]["pred_cs"].get("subsample", {}).get("mean_ic"),
        "label": res["signals"]["pred_cs"].get("label"),
        "mde": res["signals"]["pred_cs"].get("mde"),
        "tags": res["signals"]["pred_cs"].get("tags"),
        "n_folds": len(plan.folds),
    }
    meta = {
        "universe": universe, "horizon_days": horizon, "ablation": ablation,
        "candidate_id": cfg["candidate_id"],
        "dataset_hash": inputs.manifest["dataset_hash"], "config_hash": chash,
        "git_commit": _git_commit(), "n_folds": len(plan.folds),
        "n_eff_by_fold_summary": f"{ptab['n_eff'].to_numpy().min():.0f} a "
        f"{ptab['n_eff'].to_numpy().max():.0f}",
        "n_test_rows": panel.height,
        "effect": float(pre["effect_of_interest_rankic"]),
    }  # fmt: skip
    run_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "meta": {
            **meta, "date": now.isoformat(), "new_trial": is_new, "seeds": {"eval": seed},
            "n_perm": n_perm, "n_boot": n_boot,
            "interim_hash": inputs.manifest["interim_hash"],
            "input_gate": inputs.manifest.get("input_gate"),
            "final_test_opened": False, "survivorship_bias": True,
            "trials_in_ledger": len({r["config_hash"] for r in read_trials(
                experiments_dir / "trials_log.csv") if r["universe_id"] == universe
                and int(r["horizon_days"]) == horizon}),
            "max_trials": int(pre["vertical_cut"]["max_config_hashes_per_horizon"]),
        },
        "config": cfg,
        "folds": records,
        "results": res,
    }  # fmt: skip
    (run_dir / "run.json").write_text(
        json.dumps(_clean(record), indent=2, sort_keys=True), encoding="utf8"
    )
    ftab.write_csv(run_dir / "folds.csv")
    panel.select(
        "company_id", "date", "fold", "pred_cs", "pred_abs", "market", "y", "y_cs",
        "entry_date", "label_end_date",
    ).write_parquet(run_dir / "predictions.parquet")  # fmt: skip
    (run_dir / "informe.md").write_text(render_report(res, meta), encoding="utf8")

    # N_eff por fold en el manifiesto del dataset (CV-5 lo dejó nulo; no entra en el hash).
    mpath = dataset_dir / asm.MANIFEST_FILE
    manifest = json.loads(mpath.read_text(encoding="utf8"))
    manifest["n_eff_by_fold"] = _clean(ptab.to_dicts())
    mpath.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf8")

    if register and ablation is None and not is_lgbm:
        register_challenger(
            models_root, universe, horizon, rows, plan, cfg, chash, inputs, _clean(summary), now
        )
    return run_dir
