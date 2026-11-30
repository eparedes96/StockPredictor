# ruff: noqa: E501
"""Informe del corte vertical (CV-11): diagnósticos de solo lectura sobre runs ya hechos.

No entrena nada ni abre el test final. Reutiliza las predicciones de CV-8 (``predictions.parquet``),
el dataset de CV-5 y el backtest de CV-10. Cuatro diagnósticos que responden a las preguntas
abiertas de CV-8, CV-10 y CV-3:

* ``alpha_diagnostics``: dónde cae el alfa de Ridge y qué forma tiene la curva interna de RankIC
  (solo datos de train de cada fold, guardados en ``run.json``).
* ``feature_correlations``: colinealidad de las 8 features por rango (pooled y media por fecha),
  autovalores, número de condición y VIF.
* ``backtest_decomposition``: exposición frente a selección. Regresión del exceso mensual de la
  cartera larga del Ridge sobre la equiponderada frente al exceso de la cartera larga de baja
  volatilidad, con bootstrap circular de bloques.
* ``archive_status``: fechas y filas del archivo de predicciones, y cuántas han madurado.

Todo lleva "con sesgo de supervivencia". Los diagnósticos son descriptivos: no se usan para
seleccionar nada, y cualquier cambio de configuración posterior es un hash nuevo (ADR 0038).
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stockpredictor import horizons as horizons_cfg
from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation import backtest_run as br
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_signed
from stockpredictor.features.technical import TECHNICAL_FEATURES
from stockpredictor.transform import target

REPO_ROOT = Path(__file__).resolve().parents[3]
CODE_VERSION = "cv11.1"
SEED = 20261129
N_BOOT = 2000
BLOCK = bt.BOOT_BLOCK
RANK_COLS = tuple(f"{f}_rank" for f in TECHNICAL_FEATURES)
TAG = "con sesgo de supervivencia"


# ---------------------------------------------------------------- alfa


def alpha_diagnostics(run: dict[str, Any]) -> dict[str, Any]:
    """Alfa elegido por fold y forma de la curva interna (RankIC de validación por alfa)."""
    folds = run["folds"]
    grid = sorted(float(a) for a in run["config"]["alpha_grid"])
    top, low = grid[-1], grid[0]
    chosen = [float(f["alpha"]) for f in folds]
    curves = []
    for f in folds:
        sc = {float(a): v for a, v in f["alpha_scores"].items()}
        v = np.array([sc[a] if sc.get(a) is not None else np.nan for a in grid])
        curves.append(v)
    c = np.vstack(curves)  # folds x grid
    rng = np.nanmax(c, axis=1) - np.nanmin(c, axis=1)
    # monótona creciente (no estricta) en alfa: el óptimo está en el borde por construcción
    mono = [bool(np.all(np.diff(row[np.isfinite(row)]) >= -1e-12)) for row in c]
    coef = np.array([f["coef"] for f in folds])
    sign_share = np.mean(np.sign(coef) == np.sign(np.nanmedian(coef, axis=0)), axis=0)
    coef_norm = np.linalg.norm(coef, axis=1)
    # coseno entre el vector de coeficientes de cada fold y el de los demás (dirección estable)
    unit = coef / np.where(coef_norm[:, None] > 0, coef_norm[:, None], 1.0)
    cos = unit @ unit.T
    off = cos[np.triu_indices(len(folds), 1)]
    return {
        "grid": grid,
        "chosen": chosen,
        "n_folds": len(folds),
        "n_top_edge": int(sum(a == top for a in chosen)),
        "n_ge_1000": int(sum(a >= 1000 for a in chosen)),
        "n_low_edge": int(sum(a == low for a in chosen)),
        "curve_by_fold": c.tolist(),
        "mean_curve": np.nanmean(c, axis=0).tolist(),
        "range_median": float(np.nanmedian(rng)),
        "range_max": float(np.nanmax(rng)),
        "n_monotone": int(sum(mono)),
        "coef_names": list(run["config"]["features"]),
        "coef_median": np.nanmedian(coef, axis=0).tolist(),
        "coef_sign_share": sign_share.tolist(),
        "coef_norm_median": float(np.median(coef_norm)),
        "cosine_median": float(np.median(off)),
        "cosine_min": float(np.min(off)),
    }


# ---------------------------------------------------------------- correlaciones


def feature_correlations(dataset: pl.DataFrame, min_names: int = 10) -> dict[str, Any]:
    """Correlaciones entre las 8 features por rango.

    ``pooled``: Pearson sobre todas las filas (las features ya son rangos por fecha, así que es
    Spearman agrupado). ``per_date``: media por fecha de la correlación de Pearson entre rangos
    (Spearman transversal). VIF y número de condición sobre la matriz agrupada.
    """
    cols = list(RANK_COLS)
    d = dataset.select("date", *cols).drop_nulls()
    x = d.select(cols).to_numpy().astype(float)
    pooled = np.corrcoef(x, rowvar=False)
    mats = []
    for _, g in d.group_by("date", maintain_order=True):
        if g.height >= min_names:
            xs = g.select(cols).to_numpy().astype(float)
            if np.all(xs.std(axis=0) > 0):
                mats.append(np.corrcoef(xs, rowvar=False))
    per_date = np.nanmean(np.stack(mats), axis=0)
    eig = np.linalg.eigvalsh(pooled)[::-1]
    vif = np.empty(len(cols))
    for k in range(len(cols)):  # VIF = 1/(1-R²) de regresar la feature k sobre las demás
        others = np.delete(np.arange(len(cols)), k)
        coef = np.linalg.lstsq(x[:, others], x[:, k], rcond=None)[0]
        r2 = 1.0 - float(np.var(x[:, k] - x[:, others] @ coef) / np.var(x[:, k]))
        vif[k] = 1.0 / (1.0 - r2) if r2 < 1.0 - 1e-12 else float("inf")
    pairs = [
        (cols[i], cols[j], float(pooled[i, j]))
        for i in range(len(cols))
        for j in range(i + 1, len(cols))
        if abs(pooled[i, j]) >= 0.8
    ]
    return {
        "cols": cols,
        "n_rows": int(x.shape[0]),
        "n_dates": len(mats),
        "pooled": pooled.tolist(),
        "per_date": per_date.tolist(),
        "eigenvalues": eig.tolist(),
        "cond_number": float(math.sqrt(eig[0] / eig[-1])) if eig[-1] > 0 else float("inf"),
        "vif": dict(zip(cols, (float(v) for v in vif), strict=True)),
        "pairs_ge_08": sorted(pairs, key=lambda t: -abs(t[2])),
        "pc_share": (eig / eig.sum()).tolist(),
    }


# ---------------------------------------------------------------- descomposición del backtest


def _ols(y: np.ndarray, xs: np.ndarray) -> np.ndarray:
    a = np.column_stack([np.ones(len(y)), xs])
    return np.linalg.lstsq(a, y, rcond=None)[0]


def _boot_idx(n: int, n_boot: int, seed: int, block: int = BLOCK) -> np.ndarray:
    rng = np.random.default_rng(seed)
    nb = math.ceil(n / block)
    starts = rng.integers(0, n, size=(n_boot, nb))
    return ((starts[:, :, None] + np.arange(block)[None, None, :]) % n).reshape(n_boot, -1)[:, :n]


def _ci(v: np.ndarray) -> tuple[float, float]:
    lo, hi = np.nanpercentile(v, [2.5, 97.5])
    return float(lo), float(hi)


def _series(ports: dict[str, bt.Portfolio], scheme: str, costs: bt.CostSpec | None) -> pl.DataFrame:
    p = ports[scheme]
    r = (
        np.asarray([q.gross for q in p.periods])
        if costs is None
        else bt.net_returns(p, costs, "mid", "epoch")
    )
    return pl.DataFrame({"date": [q.date for q in p.periods], "r": r})


def backtest_decomposition(
    cv8_run_dir: Path,
    dataset_dir: Path,
    interim_dir: Path,
    config_dir: Path = CONFIG_DIR,
    n_boot: int = N_BOOT,
    seed: int = SEED,
    common_set: bool = True,
) -> dict[str, Any]:
    """Exposición frente a selección del tercil alto largo del Ridge (bruto y neto epoch/medio).

    * ``active = r_ridge_top − r_ew``; ``lv = r_lowvol_top − r_ew``.
    * ``active = a + b·lv + e`` (OLS; a anualizado). ``b·lv`` es la inclinación a baja volatilidad
      (exposición a un factor) y ``a + e`` el resto, es decir, lo que el Ridge elige además de eso.
    * Sharpe del activo (``IR``): media/desviación anualizada del exceso, con IC por bootstrap.
    * ``r_top = a + b·r_ew + e``: beta frente a la equiponderada.
    Con ``common_set`` (por defecto) las carteras se forman sobre las filas con las cuatro señales
    no nulas, de modo que la equiponderada es una sola; sin él, cada señal usa su propio conjunto
    elegible (el Ridge, con imputación, cubre más filas que las baselines, que dejan nulo el warm-up)
    y se usa la equiponderada de Ridge en ambos excesos.
    """
    pre = load_signed(config_dir)
    panel, run, raw = br.load_panel(cv8_run_dir, dataset_dir, interim_dir)
    if common_set:
        panel = panel.drop_nulls([br.PRIMARY, *br.BASELINE_SIGNALS])
    costs = bt.CostSpec.from_preregistered(pre)
    liq = pre["vertical_cut"]["liquidity"]
    spec = bt.BacktestSpec(
        min_names=int(pre["min_names_per_date_rankic"]),
        min_value_eur=float(liq["min_value_eur"]),
        n_boot=n_boot,
    )
    schedule = bt.monthly_schedule(panel)
    pairs = (
        panel.join(schedule, on=["date", "entry_date"], how="inner")
        .select("company_id", "date", "entry_date", "next_entry_date")
        .unique()
    )
    rets = bt.holding_returns(target.price_table(raw), pairs)
    liq_t = bt.liquidity_table(raw)
    ports = {
        s: bt.build_portfolios(panel, s, rets, liq_t, schedule, spec, "primary")
        for s in (br.PRIMARY, "low_vol_60")
    }
    out: dict[str, Any] = {"n_boot": n_boot, "block": BLOCK, "tag": TAG, "common_set": common_set}
    for label, cst in (("gross", None), ("net_epoch_mid", costs)):
        rd = _series(ports[br.PRIMARY], "long_top", cst).rename({"r": "ridge"})
        ew = _series(ports[br.PRIMARY], "equal_weight", cst).rename({"r": "ew"})
        lv = _series(ports["low_vol_60"], "long_top", cst).rename({"r": "lv"})
        j = rd.join(ew, on="date").join(lv, on="date").sort("date")
        r_rd, r_ew, r_lv = (j[c].to_numpy() for c in ("ridge", "ew", "lv"))
        act, lva = r_rd - r_ew, r_lv - r_ew
        n = len(act)
        beta_full = _ols(act, lva.reshape(-1, 1))
        beta_mkt = _ols(r_rd, r_ew.reshape(-1, 1))
        resid = act - (beta_full[0] + beta_full[1] * lva)
        r2 = 1.0 - float(np.var(resid) / np.var(act)) if np.var(act) > 0 else float("nan")
        idx = _boot_idx(n, n_boot, seed)
        a_b, b_b, ir_b, bm_b, sh_b = [], [], [], [], []
        for ix in idx:
            f = _ols(act[ix], lva[ix].reshape(-1, 1))
            a_b.append(f[0] * 12)
            b_b.append(f[1])
            s = act[ix].std(ddof=1)
            ir_b.append(act[ix].mean() / s * math.sqrt(12) if s > 0 else np.nan)
            bm_b.append(_ols(r_rd[ix], r_ew[ix].reshape(-1, 1))[1])
            sh_b.append(bt.sharpe(r_rd[ix]) - bt.sharpe(r_ew[ix]))
        out[label] = {
            "n_periods": n,
            "first": str(j["date"].min()),
            "last": str(j["date"].max()),
            "sharpe": {
                "ridge_top": bt.sharpe(r_rd),
                "ew": bt.sharpe(r_ew),
                "lowvol_top": bt.sharpe(r_lv),
                "ridge_minus_ew": bt.sharpe(r_rd) - bt.sharpe(r_ew),
                "ridge_minus_ew_ci": _ci(np.array(sh_b)),
            },
            "active_ann_mean": float(act.mean() * 12),
            "active_ir": bt.sharpe(act),
            "active_ir_ci": _ci(np.array(ir_b)),
            "lowvol_active_ann_mean": float(lva.mean() * 12),
            "alpha_ann": float(beta_full[0] * 12),
            "alpha_ann_ci": _ci(np.array(a_b)),
            "beta_lowvol": float(beta_full[1]),
            "beta_lowvol_ci": _ci(np.array(b_b)),
            "r2": r2,
            "beta_vs_ew": float(beta_mkt[1]),
            "beta_vs_ew_ci": _ci(np.array(bm_b)),
            "corr_active_lowvol": float(np.corrcoef(act, lva)[0, 1]),
            "tilt_ann": float(beta_full[1] * lva.mean() * 12),
        }
    # solapamiento de la cartera larga y correlación transversal de las señales
    sig = panel.join(schedule.select("date"), on="date").drop_nulls(["pred_cs", "low_vol_60"])
    ov, rho = [], []
    for _, g in sig.group_by("date", maintain_order=True):
        if g.height < spec.min_names:
            continue
        k = max(1, g.height // 3)
        top_r = set(g.sort("pred_cs", descending=True)["company_id"].head(k).to_list())
        top_v = set(g.sort("low_vol_60", descending=True)["company_id"].head(k).to_list())
        ov.append(len(top_r & top_v) / k)
        rho.append(
            float(
                np.corrcoef(g["pred_cs"].rank().to_numpy(), g["low_vol_60"].rank().to_numpy())[0, 1]
            )
        )
    out["signal_relation"] = {
        "n_rebalances": len(ov),
        "top_tercile_overlap_mean": float(np.mean(ov)),
        "random_overlap_expected": 1 / 3,
        "rank_corr_pred_vs_lowvol_mean": float(np.mean(rho)),
    }
    out["cv8_run"] = cv8_run_dir.name
    out["horizon_days"] = int(run["meta"]["horizon_days"])
    return out


# ---------------------------------------------------------------- archivo de predicciones


def archive_status(archive_dir: Path, today: dt.date) -> dict[str, Any]:
    files = sorted(archive_dir.glob("decision_date=*/*.parquet"))
    if not files:
        return {"n_dates": 0, "rows": 0}
    df = pl.concat([pl.read_parquet(f) for f in files], how="diagonal_relaxed")
    cols = df.columns
    per = df.group_by(
        ["decision_date", "horizon_days"] if "horizon_days" in cols else ["decision_date"]
    ).agg(pl.len().alias("rows"))
    out: dict[str, Any] = {
        "n_dates": df["decision_date"].n_unique(),
        "rows": df.height,
        "first": str(df["decision_date"].min()),
        "last": str(df["decision_date"].max()),
        "per_date_horizon": per.sort("decision_date").to_dicts(),
    }
    if "label_end_date" in cols:
        exp = df["label_end_date"]
        out["earliest_label_end"] = str(exp.min())
        out["matured_by_today"] = int((exp <= today).sum())
    if "prediction_status" in cols:
        out["status_counts"] = {
            str(k): int(v) for k, v in df["prediction_status"].value_counts().iter_rows()
        }
    out["models"] = sorted(df["model_id"].unique().to_list()) if "model_id" in cols else []
    return out


# ---------------------------------------------------------------- informe


def _f(v: Any, nd: int = 3) -> str:
    return "n/d" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{nd}f}"


def _ci_s(ci: Any, nd: int = 2) -> str:
    return f"[{_f(ci[0], nd)}; {_f(ci[1], nd)}]"


def render_alpha(a: dict[str, Any], hz: int) -> str:
    grid = a["grid"]
    lines = [
        f"### h{hz}: alfa elegido por fold",
        "",
        f"Rejilla fija: {', '.join(f'{g:g}' for g in grid)}. Alfa elegido por fold: "
        f"{', '.join(f'{c:g}' for c in a['chosen'])}.",
        f"En el borde alto ({grid[-1]:g}): **{a['n_top_edge']} de {a['n_folds']}**; ≥ 1000: "
        f"**{a['n_ge_1000']} de {a['n_folds']}**; en el borde bajo: {a['n_low_edge']}.",
        "",
        "RankIC medio de validación interna por alfa (media de folds; **solo datos de train**):",
        "",
        "| " + " | ".join(f"{g:g}" for g in grid) + " |",
        "|" + "---|" * len(grid),
        "| " + " | ".join(_f(v, 4) for v in a["mean_curve"]) + " |",
        "",
        f"Amplitud de la curva por fold (máx − mín): mediana {_f(a['range_median'], 4)}, máxima "
        f"{_f(a['range_max'], 4)}. Curvas monótonas crecientes en alfa: {a['n_monotone']} de "
        f"{a['n_folds']}.",
        f"Dirección de los coeficientes: coseno mediano entre folds {_f(a['cosine_median'], 2)} "
        f"(mínimo {_f(a['cosine_min'], 2)}); norma mediana {_f(a['coef_norm_median'], 4)}.",
        "",
        "| feature | coef. mediano | % folds con el mismo signo |",
        "|---|---|---|",
    ]
    for n, c, s in zip(a["coef_names"], a["coef_median"], a["coef_sign_share"], strict=True):
        lines.append(f"| {n} | {c:+.5f} | {s * 100:.0f} % |")
    return "\n".join(lines)


def render_corr(c: dict[str, Any]) -> str:
    cols = [x.removesuffix("_rank") for x in c["cols"]]
    head = "| | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols)

    def table(m: list[list[float]]) -> str:
        rows = [
            f"| **{cols[i]}** | " + " | ".join(f"{v:+.2f}" for v in m[i]) + " |"
            for i in range(len(cols))
        ]
        return head + "\n" + "\n".join(rows)

    vif = ", ".join(f"{k.removesuffix('_rank')} {v:.1f}" for k, v in c["vif"].items())
    pairs = (
        "; ".join(
            f"{a.removesuffix('_rank')}–{b.removesuffix('_rank')} {r:+.2f}"
            for a, b, r in c["pairs_ge_08"]
        )
        or "ninguna"
    )
    pcs = ", ".join(f"{s * 100:.0f} %" for s in c["pc_share"])
    return "\n".join(
        [
            f"Filas (completas) {c['n_rows']}; fechas {c['n_dates']}. Matriz **agrupada** (Pearson sobre rangos por fecha = Spearman agrupado):",
            "",
            table(c["pooled"]),
            "",
            "Media por fecha de la correlación transversal entre rangos:",
            "",
            table(c["per_date"]),
            "",
            f"- Pares con |r| ≥ 0,8: {pairs}.",
            f"- VIF: {vif}.",
            f"- Número de condición (√ del cociente de autovalores): {c['cond_number']:.1f}. Varianza por componente principal: {pcs}.",
        ]
    )


def render_decomp(d: dict[str, Any]) -> str:
    sr = d["signal_relation"]
    lines = [
        f"Run de origen: `{d['cv8_run']}`. {d['gross']['n_periods']} rebalanceos mensuales "
        f"({d['gross']['first']} a {d['gross']['last']}); conjunto de filas: "
        f"{'común (las cuatro señales no nulas)' if d['common_set'] else 'propio de cada señal'}; bootstrap circular de bloques de {d['block']} meses, "
        f"{d['n_boot']} réplicas. **{d['tag']}; costes = supuesto.**",
        "",
        f"Relación entre señales: correlación de rangos entre `pred_cs` y `low_vol_60` por fecha, media {_f(sr['rank_corr_pred_vs_lowvol_mean'], 2)}; "
        f"solape del tercil alto {_f(sr['top_tercile_overlap_mean'], 2)} (al azar: {_f(sr['random_overlap_expected'], 2)}).",
        "",
        "| | bruto | neto (epoch, coste medio) |",
        "|---|---|---|",
    ]

    def row(name: str, fn) -> None:
        lines.append(f"| {name} | {fn(d['gross'])} | {fn(d['net_epoch_mid'])} |")

    row("Sharpe tercil alto Ridge", lambda x: _f(x["sharpe"]["ridge_top"], 2))
    row("Sharpe equiponderada de Ridge", lambda x: _f(x["sharpe"]["ew"], 2))
    row("Sharpe tercil alto baja volatilidad", lambda x: _f(x["sharpe"]["lowvol_top"], 2))
    row(
        "Sharpe Ridge − Sharpe equiponderada [IC 95 %]",
        lambda x: (
            f"{_f(x['sharpe']['ridge_minus_ew'], 2)} {_ci_s(x['sharpe']['ridge_minus_ew_ci'])}"
        ),
    )
    row("Exceso anual Ridge − equiponderada", lambda x: f"{x['active_ann_mean'] * 100:.1f} %")
    row(
        "Sharpe del exceso (IR) [IC 95 %]",
        lambda x: f"{_f(x['active_ir'], 2)} {_ci_s(x['active_ir_ci'])}",
    )
    row(
        "Exceso anual baja volatilidad − equiponderada",
        lambda x: f"{x['lowvol_active_ann_mean'] * 100:.1f} %",
    )
    row(
        "β del exceso de Ridge sobre el de baja volatilidad [IC 95 %]",
        lambda x: f"{_f(x['beta_lowvol'], 2)} {_ci_s(x['beta_lowvol_ci'])}",
    )
    row("R² de esa regresión", lambda x: _f(x["r2"], 2))
    row(
        "Parte del exceso explicada por la inclinación a baja volatilidad (anual)",
        lambda x: f"{x['tilt_ann'] * 100:.1f} %",
    )
    row(
        "α anual (selección residual) [IC 95 %]",
        lambda x: f"{x['alpha_ann'] * 100:.1f} % {_ci_s([c * 100 for c in x['alpha_ann_ci']], 1)}",
    )
    row(
        "β del tercil alto frente a la equiponderada [IC 95 %]",
        lambda x: f"{_f(x['beta_vs_ew'], 2)} {_ci_s(x['beta_vs_ew_ci'])}",
    )
    return "\n".join(lines)


# ---------------------------------------------------------------- ensamblado


def _run_row(name: str, run: dict[str, Any]) -> str:
    s = run["results"]["signals"]["pred_cs"]
    sub = s["subsample"]
    return (
        f"| {name} | {s['n_dates']} | {_f(sub['mean_ic'], 4)} | [{_f(sub['ci_low'], 3)}; {_f(sub['ci_high'], 3)}] "
        f"| {_f(sub['p_primary'], 3)} | {_f(s['mde'], 3)} | {_f(s['permutation']['p_sub_median'], 3)} | {s['label']} |"
    )


def _abs_row(name: str, run: dict[str, Any]) -> str:
    a = run["results"]["absolute"]["composed_pred_abs"]
    return f"| {name} | {_f(a['r2_oos'], 4)} [{_f(a['r2_oos_ci_low'], 4)}; {_f(a['r2_oos_ci_high'], 4)}] |"


def _backtest_summary(bt_run: dict[str, Any]) -> str:
    rows = [
        "| señal | Sharpe bruto (tercil alto largo) | Sharpe epoch medio [IC 95 %] | exceso anual neto sobre la equiponderada | Sharpe largo-corto bruto |",
        "|---|---|---|---|---|",
    ]
    for sg, name in br.SIGNAL_NAMES.items():
        e = bt_run["results"]["signals"][sg]
        lt = e["long_top"]
        m = lt["costs"]["epoch/mid"]
        rows.append(
            f"| {name} | {_f(lt['gross'].get('sharpe'), 2)} | {_f(m.get('sharpe'), 2)} {_ci_s([m.get('sharpe_ci_lo'), m.get('sharpe_ci_hi')])} "
            f"| {_f(m.get('excess_vs_equal_weight_ann', float('nan')) * 100, 1)} % | {_f(e['long_short']['gross'].get('sharpe'), 2)} |"
        )
    return "\n".join(rows)


def build_report(
    experiments_dir: Path,
    datasets_dir: Path,
    interim_dir: Path,
    archive_dir: Path,
    universe: str = "ibex35",
    horizons: tuple[int, ...] | None = None,
    today: dt.date | None = None,
    proposal_path: Path | None = None,
    n_boot: int = N_BOOT,
) -> tuple[str, dict[str, Any]]:
    """Informe de plantilla fija del corte vertical y el diccionario de diagnósticos."""
    today = today or dt.datetime.now(dt.UTC).date()
    horizons = horizons or horizons_cfg.load().confirmatory
    from stockpredictor.dataset import assemble as asm

    inter = json.loads((interim_dir / "manifest.json").read_text(encoding="utf8"))
    summ = inter.get("summary", {})
    trials = pl.read_csv(experiments_dir / "trials_log.csv")
    diag: dict[str, Any] = {"interim_hash": inter["interim_hash"], "horizons": {}}
    out: list[str] = [
        "# Informe del corte vertical (CV-11)",
        "",
        f"**{TAG}. Potencia no concluyente por diseño (MDE de P1-0 > 0,05). Costes y liquidez = supuesto. Ninguna cifra de este informe es una recomendación de inversión.** Test final: **no abierto** (`experiments/test_access_log.csv`).",
        "",
        f"Reproducción: interim `{inter['interim_hash']}` (`build-interim-prices --yahoo-snapshot 2026-11-26 --bolsamania-snapshot 2026-11-28`), luego `build-dataset`, `train-eval`, `backtest` y `report-vertical-cut` con `uv run`. Código `{CODE_VERSION}`.",
        "",
    ]
    sections: dict[int, list[str]] = {}
    for h in horizons:
        ds_dir = sorted((datasets_dir / universe / f"h{h}").iterdir())[-1]
        main_dir = next(experiments_dir.glob(f"cv8_{universe}_h{h}_main_*"))
        run = json.loads((main_dir / "run.json").read_text(encoding="utf8"))
        runs = {"Ridge (principal)": run}
        for tag in ("robust_z", "no_close_only"):
            for p in experiments_dir.glob(f"cv8_{universe}_h{h}_{tag}_*"):
                runs[f"Ridge, ablación `{tag}`"] = json.loads(
                    (p / "run.json").read_text(encoding="utf8")
                )
        for p in experiments_dir.glob(f"cv9_{universe}_h{h}_lightgbm_fixed_smoke_*"):
            runs["LightGBM (prueba de interfaz, hiperparámetros fijos)"] = json.loads(
                (p / "run.json").read_text(encoding="utf8")
            )
        bt_dir = next(
            p for p in experiments_dir.glob(f"cv10_{universe}_h{h}_*")
            if json.loads((p / "run.json").read_text(encoding="utf8"))["meta"]["cv8_run"] == main_dir.name
        )  # fmt: skip
        bt_run = json.loads((bt_dir / "run.json").read_text(encoding="utf8"))
        df, _ = asm.read_dataset(ds_dir)
        d: dict[str, Any] = {
            "alpha": alpha_diagnostics(run),
            "corr": feature_correlations(df),
            "decomp": backtest_decomposition(main_dir, ds_dir, interim_dir, n_boot=n_boot),
            "decomp_own_set": backtest_decomposition(
                main_dir, ds_dir, interim_dir, n_boot=n_boot, common_set=False
            ),
        }
        diag["horizons"][h] = {k: v for k, v in d.items()}
        n_eff = run["results"]["signals"]["pred_cs"]["subsample"]["n_eff"]
        n_tr = trials.filter((pl.col("universe_id") == universe) & (pl.col("horizon_days") == h))[
            "config_hash"
        ].n_unique()
        s: list[str] = [
            f"## IBEX 35, h{h}",
            "",
            f"Dataset `{ds_dir.name}`, N_eff = {n_eff:.0f} submuestras no solapadas, {run['meta']['n_folds']} folds walk-forward, trials usados {n_tr} de {run['meta']['max_trials']}.",
            "",
            "### RankIC de `pred_cs` frente a `y_cs` (contraste principal por submuestras no solapadas)",
            "",
            "| candidato | fechas | RankIC medio | IC 95 % | p principal | MDE | p perm. (mediana) | etiqueta |",
            "|---|---|---|---|---|---|---|---|",
            *(_run_row(k, v) for k, v in runs.items()),
            "",
            "Retorno absoluto compuesto (`pred_cs` + media histórica expansiva) frente a la media histórica, R² fuera de muestra:",
            "",
            "| candidato | R² OOS [IC 95 %] |",
            "|---|---|",
            *(_abs_row(k, v) for k, v in runs.items()),
            "",
            "### Backtest (CV-10), tercil alto solo largos, rebalanceo mensual",
            "",
            _backtest_summary(bt_run),
            "",
            "### Pregunta 1: el alfa de Ridge cae en el borde de la rejilla",
            "",
            render_alpha(d["alpha"], h),
            "",
            "### Pregunta 2: exposición frente a selección (descomposición del tercil alto largo del Ridge)",
            "",
            "**Conjunto común** (las cuatro señales no nulas; una sola equiponderada):",
            "",
            render_decomp(d["decomp"]),
            "",
            "**Sensibilidad: conjunto propio de cada señal** (es el de CV-10; el Ridge cubre filas de warm-up que las baselines dejan nulas, y eso rebaja su equiponderada de referencia):",
            "",
            render_decomp(d["decomp_own_set"]),
            "",
            "### Pregunta 3: colinealidad de las 8 features",
            "",
            render_corr(d["corr"]),
            "",
        ]
        sections[h] = s
        out.extend(s)
    summary = ["## Lectura en una página", ""]
    for h in horizons:
        hd = diag["horizons"][h]
        run = json.loads(
            next(experiments_dir.glob(f"cv8_{universe}_h{h}_main_*"))
            .joinpath("run.json")
            .read_text(encoding="utf8")
        )
        sg = run["results"]["signals"]["pred_cs"]
        sub = sg["subsample"]
        a, dc, cr = hd["alpha"], hd["decomp"]["net_epoch_mid"], hd["corr"]
        summary += [
            f"- **h{h}.** Ridge: RankIC {_f(sub['mean_ic'], 3)} (IC 95 % [{_f(sub['ci_low'], 2)}; {_f(sub['ci_high'], 2)}], p {_f(sub['p_primary'], 2)}), MDE {_f(sg['mde'], 3)} frente a un efecto de interés de 0,05: **no concluyente**. "
            f"Alfa en el borde alto en {a['n_top_edge']} de {a['n_folds']} folds (≥ 1000 en {a['n_ge_1000']}). "
            f"El exceso del tercil largo del Ridge sobre la equiponderada se explica en un R² de {_f(dc['r2'], 2)} por la inclinación a baja volatilidad (β {_f(dc['beta_lowvol'], 2)}); "
            f"α residual neto {_f(dc['alpha_ann'] * 100, 1)} % anual {_ci_s([c * 100 for c in dc['alpha_ann_ci']], 1)}. "
            f"Correlación media por fecha entre `pred_cs` y baja volatilidad {_f(hd['decomp']['signal_relation']['rank_corr_pred_vs_lowvol_mean'], 2)}. "
            f"Features: {len(cr['pairs_ge_08'])} pares con |r| ≥ 0,8 y VIF máximo {max(cr['vif'].values()):.1f}.",
        ]
    summary += [
        "- **Cómo leerlo.** Un RankIC de +0,04 a +0,07 con IC que incluye cero, sesgo de supervivencia y MDE de 0,11 a 0,28 es compatible con ruido. El Sharpe de la cartera larga (0,5 a 0,6) es sobre todo exposición a baja volatilidad, no selección; la comparación con una equiponderada propia del Ridge lo infla (ver la sensibilidad).",
        "",
    ]
    out[6:6] = summary
    st = archive_status(archive_dir, today)
    diag["archive"] = st
    out += [
        "## Archivo de predicciones (paper trading, CV-4)",
        "",
        f"Fechas de decisión archivadas: **{st['n_dates']}** ({st.get('first', 'n/d')} a {st.get('last', 'n/d')}); filas: **{st['rows']}**; estados: {st.get('status_counts', {})}; modelos: {', '.join(st.get('models', []))}.",
        f"Filas por fecha y horizonte: {st.get('per_date_horizon', [])}.",
        f"Maduradas a {today.isoformat()}: **{st.get('matured_by_today', 'n/d')}** (el primer h90 madura a partir de 90 días naturales desde la entrada, la primera semana de marzo de 2027; el primer h365, a finales de noviembre de 2027).",
        "",
        "## Lo aprendido sobre calidad de datos (interim de precios)",
        "",
        f"Del informe de calidad del interim `{inter['interim_hash']}` (`quality_report.md`): {summ}.",
        "",
        "- `close_only` (Bolsamanía): 11 empresas, 16.262 filas sin ajuste por dividendos y sin volumen; el backtest las deja pasar el filtro de liquidez (no filtrables, 9,5 % de las filas) y la ablación `no_close_only` mide su efecto.",
        "- 95 saltos de cierre sin clasificar y 8 escalones de `adj_close/close` sin declarar siguen abiertos en `data/reference/price_jump_review.csv`; no se han resuelto en el corte vertical.",
        "- Yahoo reescala el histórico al añadir dividendos: el hash de instantánea va en cada predicción archivada; sin él el paper trading no sería auditable.",
        "",
        "## Pendientes declarados (no se han resuelto aquí)",
        "",
        "- Verificación de los hashes en el PC de Enrique y en Windows (el PC no tiene el raw de Yahoo).",
        '- ITF (0,2 % desde 2021-01-16) confirmado solo en fuentes secundarias; etiquetado "parcial".',
        "- Sin composición histórica del Continuo ni acciones en circulación; sin índice de precio en el interim (la comparación contra el índice no se evalúa).",
        "",
        "## Lo que no se puede concluir",
        "",
        "- Ningún RankIC es distinguible de cero: los IC al 95 % de todos los candidatos incluyen cero y el MDE (h90 0,114; h365 0,233 a 0,284) es mayor que el efecto de interés (0,05).",
        "- Con N_eff = 62 (h90) y 13 (h365), una diferencia de 0,03 a 0,05 de RankIC entre candidatos no es evidencia de nada.",
        "- Las carteras del backtest son descriptivas: sin corrección por multiplicidad (4 señales × 6 carteras × 6 escenarios), con sesgo de supervivencia y con costes supuestos.",
        "- El LightGBM de CV-9 es una prueba de interfaz con hiperparámetros fijos; no es un candidato evaluado.",
        "- Los diagnósticos de este informe (alfa, descomposición, correlaciones) son lecturas de runs ya hechos; no seleccionan nada.",
        "",
        "## Lo que el archivo de predicciones aportará y cuándo",
        "",
        "Es la única evidencia fuera de muestra y sin sesgo de supervivencia que el proyecto acumulará: cada lunes entra una fecha de decisión con las tres baselines y el componente de mercado (hoy no hay Ridge ni LightGBM archivados). Con una decisión semanal, a h90 se solapan ~13 fechas por ventana; las primeras etiquetas maduras llegan en marzo de 2027, y no habrá más de 4 a 5 observaciones independientes por horizonte durante el primer año. El MDE de ese archivo seguirá siendo > 0,05 durante años: sirve para detectar roturas groseras, no para confirmar un RankIC de 0,05.",
        "",
    ]
    if proposal_path and proposal_path.exists():
        out += [proposal_path.read_text(encoding="utf8").rstrip(), ""]
    return "\n".join(out), diag
