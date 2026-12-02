# ruff: noqa: E501
"""Ablación pre-registrada de FS-5: precio, fundamentales y ambos frente a baja volatilidad 60.

Tres candidatos Ridge (``phase2_signal.candidates``, ADR 0051) sobre el mismo dataset ampliado
(``dataset.fundamentals``), mismas filas, folds y rejilla de alfa. Reutiliza ``training.run`` (folds,
Ridge con imputación solo con train, presupuesto de trials) y ``evaluation`` (RankIC por submuestras
no solapadas, bootstrap por bloques, backtest con costes). No abre el test final. Todo resultado
lleva "con sesgo de supervivencia".
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import yaml

from stockpredictor.dataset import fundamentals as dfu
from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation import significance
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_phase2, load_signed
from stockpredictor.interim import prices as ip
from stockpredictor.training import folds as fo
from stockpredictor.training import run as tr
from stockpredictor.transform import target

CODE_VERSION = "fs5.1"
REFERENCE = "low_vol_60"


class AblationError(RuntimeError):
    pass


def candidate_config(
    block: dict[str, Any], pre: dict[str, Any], val: dict[str, Any], horizon: int,
    dataset_hash: str, fundamentals_sha: str, universe: str, candidate_id: str,
) -> dict[str, Any]:  # fmt: skip
    """Configuración (y por tanto hash de trial) de un candidato de FS-5."""
    cfg = tr.build_config(pre, val, horizon, dataset_hash, universe, None)
    cols = dfu.candidate_columns(block, candidate_id)
    st = block["candidate_settings"]
    cfg.update(
        code_version=CODE_VERSION, candidate_id=candidate_id, features=list(cols),
        normalization=st["normalization"], imputation=st["imputation"],
        alpha_grid=list(st["alpha_grid"]), fundamentals_sha256=fundamentals_sha,
    )  # fmt: skip
    return cfg


def _ols_stats(y: np.ndarray, x: np.ndarray) -> dict[str, float]:
    """Regresión ``y = a + b x``: ``alpha`` (media mensual), ``beta`` y R²."""
    if len(y) < 3 or np.var(x) == 0:
        return {"alpha_monthly": float("nan"), "beta": float("nan"), "r2": float("nan")}
    b = float(np.cov(x, y, ddof=1)[0, 1] / np.var(x, ddof=1))
    a = float(np.mean(y) - b * np.mean(x))
    resid = y - a - b * x
    r2 = 1.0 - float(np.var(resid) / np.var(y)) if np.var(y) > 0 else float("nan")
    return {"alpha_monthly": a, "beta": b, "r2": r2}


def net_comparison(
    panel: pl.DataFrame, signals: list[str], horizon: int, raw: pl.DataFrame,
    pre: dict[str, Any], n_boot: int, seed: int,
) -> dict[str, Any]:  # fmt: skip
    """Cartera larga (tercil alto) de cada señal sobre el **conjunto común** de filas, con costes.

    Devuelve por señal el retorno anual neto (escenario ``mid``, régimen ``today`` y ``epoch``), la
    diferencia con baja volatilidad 60 con IC por bloques, y la descomposición del exceso sobre la
    equiponderada frente al exceso de baja volatilidad (R², beta, alfa residual).
    """
    costs = bt.CostSpec.from_preregistered(pre)
    spec = bt.BacktestSpec(
        min_names=int(pre["min_names_per_date_rankic"]),
        min_value_eur=float(pre["vertical_cut"]["liquidity"]["min_value_eur"]), n_boot=n_boot,
        seed=seed,
    )  # fmt: skip
    common = panel.filter(pl.all_horizontal([pl.col(s).is_not_null() for s in signals]))
    prices = target.price_table(raw)
    schedule = bt.monthly_schedule(common)
    pairs = (
        common.join(schedule, on=["date", "entry_date"], how="inner")
        .select("company_id", "date", "entry_date", "next_entry_date").unique()
    )  # fmt: skip
    rets = bt.holding_returns(prices, pairs)
    liq = bt.liquidity_table(raw)
    ports = {s: bt.build_portfolios(common, s, rets, liq, schedule, spec) for s in signals}
    ref = ports[REFERENCE]
    n = len(ref["long_top"].periods)
    block = max(1, int(np.ceil(horizon / 30)))
    out: dict[str, Any] = {"common_rows": common.height, "n_periods": n, "signals": {}}
    ew = np.asarray([p.gross for p in ref["equal_weight"].periods], dtype=float)
    lv = np.asarray([p.gross for p in ref["long_top"].periods], dtype=float) - ew
    for s in signals:
        lt = ports[s]["long_top"]
        if len(lt.periods) != n:
            raise AblationError(f"{s}: {len(lt.periods)} periodos frente a {n} de la referencia")
        e: dict[str, Any] = {}
        for regime in costs.regimes:
            net = bt.net_returns(lt, costs, "mid", regime)
            refn = bt.net_returns(ref["long_top"], costs, "mid", regime)
            diff = net - refn
            e[f"{regime}/mid"] = {
                "ann_return": float(np.mean(net) * bt.PERIODS_PER_YEAR),
                "ann_diff_vs_reference": float(np.mean(diff) * bt.PERIODS_PER_YEAR),
                "diff_bootstrap": significance.block_bootstrap(
                    diff * bt.PERIODS_PER_YEAR, block, n_boot=n_boot, seed=seed
                ),
            }
        gross = np.asarray([p.gross for p in lt.periods], dtype=float)
        e["gross_ann_return"] = float(np.mean(gross) * bt.PERIODS_PER_YEAR)
        e["excess_vs_lowvol"] = _ols_stats(gross - ew, lv) if s != REFERENCE else None
        out["signals"][s] = e
    return out


def imputation_table(
    rows: pl.DataFrame, plan: fo.FoldPlan, columns: tuple[str, ...], candidate: str
) -> pl.DataFrame:
    parts = []
    for f in plan.folds:
        t = dfu.imputation_share(f.rows(rows, "train"), f.rows(rows, "test"), columns)
        parts.append(t.with_columns(fold=pl.lit(f.index), candidate=pl.lit(candidate)))
    return pl.concat(parts).select(
        "candidate", "fold", "column", "train_null_share", "test_null_share"
    )


def run_horizon(
    dataset_dir: Path, interim_dir: Path, experiments_dir: Path, horizon: int,
    universe: str = "ibex35", n_perm: int = 1000, n_boot: int = 2000,
    seed: int = significance.DEFAULT_SEED, config_dir: Path = CONFIG_DIR, now: dt.date | None = None,
    legacy_no_gate: bool = False,
) -> Path:  # fmt: skip
    """Un horizonte: tres candidatos, contrastes, costes y diagnóstico de imputación."""
    block = load_phase2(config_dir)
    pre = load_signed(config_dir)
    val = yaml.safe_load((config_dir / "validation.yaml").read_text(encoding="utf8"))
    if val.get("reserved_calendar", {}).get("opened"):
        raise RuntimeError("el test final figura como abierto: FS-5 no entrena en ese estado")
    inputs = tr.load_inputs(dataset_dir, interim_dir)
    if inputs.manifest["horizon_days"] != horizon:
        raise tr.InputMismatch("el dataset no es del horizonte pedido")
    ftab, fmeta = dfu.read_table(dataset_dir)
    fgate = fmeta.get("gate")
    if not legacy_no_gate and (fgate is None or fgate.get("mode") != "verdict"):
        raise AblationError(
            "la tabla de fundamentales del dataset no tiene veredicto de entrada (gate): "
            "reconstrúyelo con `build-dataset --verdict` o usa --legacy-no-gate explícito"
        )
    keys = list(dfu.KEYS)
    df = inputs.df.join(ftab, on=keys, how="left", validate="1:1")
    if df["is_financial"].null_count():
        raise AblationError("filas del dataset sin fila en la tabla de fundamentales")
    df = df.join(tr.market_component(df), on="date", how="left")
    now = now or dt.datetime.now(dt.UTC).date()
    ids = [c["id"] for c in block["candidates"]]
    cap = int(block["trial_budget"]["max_config_hashes_total_confirmatory"])
    planned = int(block["trial_budget"]["planned"]["fs5"])
    cfgs = {
        c: candidate_config(
            block, pre, val, horizon, inputs.manifest["dataset_hash"], fmeta["sha256"], universe, c
        )
        for c in ids
    }  # fmt: skip
    hashes = {c: tr.config_hash(cfgs[c]) for c in ids}
    run_dir = experiments_dir / f"fs5_{universe}_h{horizon}_{'-'.join(hashes[c][:8] for c in ids)}"
    ledger = experiments_dir / "trials_log.csv"
    new = 0
    for c in ids:  # primero todos los hashes: si no caben, nada se entrena
        known = {r["config_hash"] for r in tr.read_trials(ledger)}
        if hashes[c] not in known:
            new += 1
    if new > planned:
        raise tr.TrialBudgetExceeded(f"FS-5 gastaría {new} hashes; planificados {planned}")
    for c in ids:
        tr.register_trial(
            ledger,
            {
                "date": now.isoformat(), "universe_id": universe, "horizon_days": horizon,
                "config_hash": hashes[c], "candidate_id": c, "ablation": "",
                "dataset_hash": cfgs[c]["dataset_hash"], "git_commit": tr._git_commit() or "",
                "run_dir": run_dir.name,
            },
            cap,
        )  # fmt: skip
    new = sum(
        1 for r in tr.read_trials(ledger) if r["run_dir"] == run_dir.name
    )  # gastados por este run
    total_hashes = len(
        {
            r["config_hash"] for r in tr.read_trials(ledger)
            if r["universe_id"] == universe and int(r["horizon_days"]) == horizon
        }
    )  # fmt: skip

    params = fo.FoldParams.from_config(pre, val)
    plan = fo.walk_forward_splits(inputs.decisions, inputs.sessions, params)
    rows = df.filter(tr.row_mask(None))
    min_names = int(pre["min_names_per_date_rankic"])
    panel: pl.DataFrame | None = None
    folds_rec: dict[str, Any] = {}
    imp: list[pl.DataFrame] = []
    for c in ids:
        cols = tuple(cfgs[c]["features"])
        p, rec = tr.walk_forward_predict(
            rows, plan, cols, cfgs[c]["alpha_grid"], False, min_names
        )  # fmt: skip
        folds_rec[c] = rec
        imp.append(imputation_table(rows, plan, cols, c))
        p = p.sort(*keys)
        if panel is None:
            panel = p.rename({"pred_cs": f"pred_{c}"})
        else:
            if not p.select(keys).equals(panel.select(keys)):
                raise AblationError("los candidatos no comparten filas de test")
            panel = panel.with_columns(p["pred_cs"].alias(f"pred_{c}"))
    assert panel is not None
    sigs = [f"pred_{c}" for c in ids]
    res: dict[str, Any] = {"signals": {}, "contrasts": {}}
    for s in (*sigs, *tr.BASELINES):
        res["signals"][s] = tr._signal_report(panel, s, horizon, pre, n_perm, n_boot, seed)
    fam = block["multiplicity"]
    pairs = [
        (f"pred_{x['candidate']}", f"pred_{x['against']}" if x["against"] in ids else x["against"], "confirmatory")
        for x in fam["confirmatory_family"] if x["horizon_days"] == horizon
    ] + [
        (f"pred_{x['candidate']}", f"pred_{x['against']}" if x["against"] in ids else x["against"], "secondary")
        for x in fam["secondary_contrasts"]
    ] + [(f"pred_{ids[0]}", REFERENCE, "context")]  # fmt: skip
    for a, b, role in pairs:
        r = tr.paired_difference(panel, a, b, horizon, pre, n_boot, seed)
        r["role"] = role
        res["contrasts"][f"{a}_vs_{b}"] = r
    raw = pl.read_parquet(interim_dir / ip.PRICES_FILE)
    res["net"] = net_comparison(panel, [*sigs, REFERENCE], horizon, raw, pre, n_boot, seed)
    imptab = pl.concat(imp)
    res["imputation_summary"] = {
        r["candidate"]: {
            c["column"]: {k: c[k] for k in c if k != "column"}
            for c in imptab.filter(pl.col("candidate") == r["candidate"])
            .group_by("column", maintain_order=True)
            .agg(
                train_mean=pl.col("train_null_share").mean(),
                train_max=pl.col("train_null_share").max(),
                test_mean=pl.col("test_null_share").mean(),
                test_min=pl.col("test_null_share").min(),
                test_max=pl.col("test_null_share").max(),
            )
            .to_dicts()
        }
        for r in imptab.select("candidate").unique().to_dicts()
    }
    ptab = fo.plan_table(plan, horizon)
    meta = {
        "universe": universe, "horizon_days": horizon, "date": now.isoformat(),
        "dataset_hash": inputs.manifest["dataset_hash"], "interim_hash": inputs.manifest["interim_hash"],
        "fundamentals": fmeta, "config_hashes": hashes, "git_commit": tr._git_commit(),
        "n_folds": len(plan.folds), "n_eff_by_fold": ptab["n_eff"].to_list(),
        "n_test_rows": panel.height, "trials_at_horizon_after_run": total_hashes,
        "new_hashes_spent": new, "trial_cap": cap, "final_test_opened": False,
        "survivorship_bias": True, "seeds": {"eval": seed}, "n_perm": n_perm, "n_boot": n_boot,
        "effect": float(pre["effect_of_interest_rankic"]),
    }  # fmt: skip
    run_dir.mkdir(parents=True, exist_ok=True)
    record = {"meta": meta, "configs": cfgs, "folds": folds_rec, "results": res}
    (run_dir / "run.json").write_text(
        json.dumps(tr._clean(record), indent=2, sort_keys=True), encoding="utf8"
    )
    imptab.write_csv(run_dir / "imputation_share.csv")
    panel.select(
        *keys, "fold", *sigs, *tr.BASELINES, "market", "y", "y_cs", "entry_date", "label_end_date"
    ).write_parquet(run_dir / "predictions.parquet")
    return run_dir


def load_dataset_dir(datasets_dir: Path, universe: str, horizon: int) -> Path:
    """Único dataset del horizonte que trae fundamentales."""
    c = [
        p.parent
        for p in sorted((datasets_dir / universe / f"h{horizon}").glob("*/manifest.json"))
        if "fundamentals" in json.loads(p.read_text(encoding="utf8"))
    ]
    if len(c) != 1:
        raise AblationError(
            f"h{horizon}: {len(c)} datasets con fundamentales; indica --dataset-dir"
        )
    return c[0]
