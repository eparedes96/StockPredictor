# ruff: noqa: E501
"""MH-4: curva de horizontes con corrección por familia (ADR 0050 y 0051).

Para cada horizonte y señal (``ridge_price`` y las tres baselines transversales, sobre las mismas
filas fuera de muestra) se calcula el RankIC por submuestras no solapadas (ADR 0022), su MDE y la
cartera neta con tenencia = horizonte (MH-3). La corrección por familia es un **máximo-t por
bootstrap conjunto de bloques de meses** (Romano-Wolf de un paso): los IC mensuales de los cuatro
horizontes se remuestrean con los mismos bloques (mantiene la correlación entre horizontes y la
dependencia serial), se centran y se compara el |t| observado de cada celda con la distribución
del máximo de |t| entre horizontes. Es la implementación del contraste de máximo del ADR 0050; la
permutación de nombres por fecha se descartó porque subestima la varianza con etiquetas solapadas
(``evaluation/permutation.py``). Fallback pre-registrado: Holm entre horizontes. Ninguna celda
exploratoria (h30, h182) sostiene una afirmación de superioridad.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stockpredictor import horizons as horizons_cfg
from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation import metrics, mh3, significance
from stockpredictor.evaluation import multiplicity as mp
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_phase2, load_signed
from stockpredictor.interim import prices as ip
from stockpredictor.transform import target

CODE_VERSION = "mh4.1"
SURV = significance.SURVIVORSHIP_TAG
CANDIDATE_SIGNAL = "pred_ridge_price"
SIGNALS = (CANDIDATE_SIGNAL, "low_vol_60", "reversal_1m", "momentum_12_1")
NAMES = {
    CANDIDATE_SIGNAL: "ridge_price", "low_vol_60": "baja volatilidad 60",
    "reversal_1m": "reversión 1m", "momentum_12_1": "momentum 12-1",
}  # fmt: skip


def monthly_ic(panel: pl.DataFrame, signal: str, min_names: int) -> pl.DataFrame:
    """RankIC medio por mes de entrada (``year*12+month-1``); cada mes es una observación."""
    ic = metrics.rank_ic_by_date(panel, signal, min_names)
    return (
        ic.with_columns(m=pl.col("entry_date").dt.year() * 12 + pl.col("entry_date").dt.month() - 1)
        .group_by("m").agg(ic=pl.col("ic").mean()).sort("m")
    )  # fmt: skip


def month_matrix(series: dict[int, pl.DataFrame]) -> tuple[np.ndarray, list[int]]:
    """Matriz meses × horizontes (NaN donde el horizonte no tiene dato ese mes)."""
    hs = sorted(series)
    lo = min(int(s["m"].min()) for s in series.values())  # type: ignore[arg-type]
    hi = max(int(s["m"].max()) for s in series.values())  # type: ignore[arg-type]
    x = np.full((hi - lo + 1, len(hs)), np.nan)
    for j, h in enumerate(hs):
        s = series[h]
        x[s["m"].to_numpy() - lo, j] = s["ic"].to_numpy()
    return x, hs


def max_t_bootstrap(
    x: np.ndarray, block: int, n_boot: int, seed: int, se_floor: np.ndarray | None = None
) -> dict[str, np.ndarray]:
    """Máximo-t (un paso) sobre columnas con bloques móviles conjuntos de filas.

    ``se_floor``: error típico mínimo por columna (el de las submuestras no solapadas, contraste
    principal de ADR 0022). El bootstrap de bloques de un solo paso da errores típicos menores que
    ese, y un p corregido menor que el principal no tiene sentido: se usa el mayor de los dos.

    ``p_unadj``: p bilateral de cada columna por separado; ``p_adj``: contra el máximo de |t*|.
    """
    n, k = x.shape
    mean = np.nanmean(x, axis=0)
    xc = np.nan_to_num(x - mean)
    ok = (~np.isnan(x)).astype(float)
    rng = np.random.default_rng(seed)
    idx = significance.block_indices(n, block, n_boot, rng)
    cnt = ok[idx].sum(axis=1)  # (B, k)
    boot = np.where(cnt > 0, xc[idx].sum(axis=1) / np.maximum(cnt, 1), np.nan)
    se = np.nanstd(boot, axis=0, ddof=1)
    se_boot = se.copy()
    if se_floor is not None:
        se = np.fmax(se, se_floor)
    t_obs = np.where(se > 0, mean / se, np.nan)
    t_star = np.abs(boot / se)
    mx = np.nanmax(t_star, axis=1)
    p_adj = np.array([(1 + np.sum(mx >= abs(t_obs[j]) - 1e-12)) / (n_boot + 1) for j in range(k)])
    p_un = np.array(
        [(1 + np.sum(t_star[:, j] >= abs(t_obs[j]) - 1e-12)) / (n_boot + 1) for j in range(k)]
    )
    return {"mean": mean, "se": se, "se_boot": se_boot, "t": t_obs, "p_unadj": p_un, "p_adj": p_adj}


def effective_tests(corr: np.ndarray) -> float:
    """Número efectivo de contrastes (Li-Ji) a partir de los autovalores de la correlación."""
    c = np.nan_to_num(corr, nan=0.0)
    np.fill_diagonal(c, 1.0)
    ev = np.round(np.clip(np.linalg.eigvalsh(c), 0.0, None), 9)
    return float(np.sum((ev >= 1).astype(float) + (ev - np.floor(ev))))


def pairwise_corr(x: np.ndarray) -> np.ndarray:
    k = x.shape[1]
    out = np.eye(k)
    for i in range(k):
        for j in range(i + 1, k):
            m = ~(np.isnan(x[:, i]) | np.isnan(x[:, j]))
            out[i, j] = out[j, i] = (
                float(np.corrcoef(x[m, i], x[m, j])[0, 1]) if m.sum() > 2 else np.nan
            )
    return out


def load_panels(run_dirs: dict[int, Path]) -> dict[int, pl.DataFrame]:
    """Filas fuera de muestra comunes a las cuatro señales, por horizonte."""
    out = {}
    for h, d in run_dirs.items():
        p = pl.read_parquet(d / "predictions.parquet")
        out[h] = p.filter(pl.all_horizontal([pl.col(s).is_not_null() for s in SIGNALS]))
    return out


def evaluate(
    panels: dict[int, pl.DataFrame], pre: dict[str, Any], n_perm: int, n_boot: int, seed: int
) -> dict[str, Any]:
    min_names = int(pre["min_names_per_date_rankic"])
    cells: dict[str, Any] = {}
    for h, panel in sorted(panels.items()):
        for s in SIGNALS:
            r = significance.evaluate_signal(
                panel, s, h, effect=float(pre["effect_of_interest_rankic"]), min_names=min_names,
                survivorship_bias=True, n_perm=n_perm, n_boot=n_boot, seed=seed,
            )  # fmt: skip
            cells[f"{s}/{h}"] = {"horizon": h, "signal": s, **r}
    joint: dict[str, Any] = {}
    block = max(1, math.ceil(max(panels) / 30)) + 1
    for s in SIGNALS:
        x, hs = month_matrix({h: monthly_ic(p, s, min_names) for h, p in panels.items()})
        floor = np.array([cells[f"{s}/{h}"].get("subsample", {}).get("se", np.nan) for h in hs])
        res = max_t_bootstrap(x, block, n_boot, seed, floor)
        corr = pairwise_corr(x)
        holm = mp.holm_adjust(
            [float(cells[f"{s}/{h}"].get("subsample", {}).get("p_primary", np.nan)) for h in hs]
        )
        joint[s] = {
            "horizons": hs, "months": int(x.shape[0]), "block_months": block,
            "mean": res["mean"].tolist(), "se": res["se"].tolist(), "se_boot": res["se_boot"].tolist(), "t": res["t"].tolist(),
            "p_unadj": res["p_unadj"].tolist(), "p_maxt": res["p_adj"].tolist(), "p_holm": holm,
            "corr": corr.tolist(), "n_effective_tests": effective_tests(corr),
        }  # fmt: skip
    return {"cells": cells, "joint": joint}


def net_table(
    panels: dict[int, pl.DataFrame], interim_dir: Path, pre: dict[str, Any]
) -> pl.DataFrame:
    raw = pl.read_parquet(interim_dir / ip.PRICES_FILE)
    if "is_test_data" in raw.columns:
        raw = raw.filter(~pl.col("is_test_data"))
    costs = bt.CostSpec.from_preregistered(pre)
    spec = bt.BacktestSpec(
        min_names=int(pre["min_names_per_date_rankic"]),
        min_value_eur=float(pre["vertical_cut"]["liquidity"]["min_value_eur"]),
    )
    return mh3.run_mh3(panels, target.price_table(raw), raw, SIGNALS, costs, spec)


def _f(v: Any, nd: int = 3) -> str:
    return "n/d" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{nd}f}"


def _pct(v: Any) -> str:
    return "n/d" if v is None or not math.isfinite(v) else f"{100 * v:.1f} %"


def render(
    res: dict[str, Any], net: pl.DataFrame, meta: dict[str, Any], roles: dict[int, str],
    label: str = "IBEX", step: str = "MH-4", survivorship: str = SURV, cand_note: str | None = None,
) -> str:  # fmt: skip
    hs = sorted(roles)
    out = [
        f"# {step}: curva de horizontes con corrección por familia ({label}, solo precio)",
        "",
        f"**{survivorship}; costes = supuesto; descriptivo.** Investigación cuantitativa, no es una recomendación de inversión. Test final **no abierto**.",
        "",
        f"Interim `{meta['interim_hash']}`, commit `{meta['git_commit']}`, configuración `{meta['config_hash']}`. "
        + (
            cand_note
            or "Candidato: `ridge_price` (las 8 features de precio, hash de FS-5 a h90 y h365; hash propio a h30 y h182). "
        )
        + "Referencias: baja volatilidad 60, reversión 1m y momentum 12-1. Todas las señales sobre las **mismas filas** (las de test del Ridge).",
        "",
        "## Presupuesto de hashes (ADR 0050)",
        "",
        f"| h | rol | hash | nuevo en {step} | hashes en el horizonte tras {step} | techo |",
        "|---|---|---|---|---|---|",
    ]
    for h in hs:
        m = meta["hashes"][str(h)]
        out.append(
            f"| {h} | {roles[h]} | `{m['hash']}` | {'sí' if m['new'] else 'no'} | {m['after']} | {m['cap']} |"
        )
    out += [
        "",
        "## Curva: RankIC por submuestras no solapadas, sin corregir y corregido",
        "",
        "`p` = contraste principal de submuestras (ADR 0022). `p máx-t` = máximo-t conjunto entre los cuatro horizontes de la misma señal (corrección por familia, mes como unidad, bootstrap de bloques, error típico = el mayor entre el del bootstrap y el de las submuestras). "
        "`p Holm` = fallback pre-registrado. Una celda solo es hallazgo si `p máx-t < 0,05`, el horizonte es confirmatorio y el MDE ≤ 0,05; con estos MDE ninguna lo es por diseño.",
        "",
        "| señal | h | rol | N_eff | RankIC medio | IC 95 % | p | p máx-t | p Holm | MDE | etiqueta |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in SIGNALS:
        j = res["joint"][s]
        for i, h in enumerate(j["horizons"]):
            c = res["cells"][f"{s}/{h}"]
            sub = c.get("subsample", {})
            out.append(
                f"| {NAMES[s]} | {h} | {roles[h]} | {_f(sub.get('n_eff'), 0)} | {_f(sub.get('mean_ic'))} | "
                f"[{_f(sub.get('ci_low'))}, {_f(sub.get('ci_high'))}] | {_f(sub.get('p_primary'))} | {_f(j['p_maxt'][i])} | {_f(j['p_holm'][i])} | "
                f"{_f(c.get('mde'))} | {c.get('label', '')} |"
            )
    out += [
        "",
        "## Correlación entre horizontes del IC mensual y número efectivo de contrastes",
        "",
    ]
    out.append("| señal | " + " | ".join(f"h{h}" for h in hs) + " | contrastes efectivos (de 4) |")
    out.append("|---|" + "---|" * (len(hs) + 1))
    for s in SIGNALS:
        j = res["joint"][s]
        rows = ["; ".join(_f(v, 2) for v in r) for r in j["corr"]]
        out.append(
            f"| {NAMES[s]} | "
            + " | ".join(f"`{r}`" for r in rows)
            + f" | {_f(j['n_effective_tests'], 2)} |"
        )
    out += [
        "",
        "Cada celda de correlación es la fila de ese horizonte (orden h"
        + ", h".join(str(h) for h in hs)
        + ").",
        "",
        "## Cartera larga (tercil alto), tenencia = horizonte, neta de costes (supuesto)",
        "",
        "Ventaja sobre la equiponderada del universo elegible con el mismo calendario (MH-3). `neta` = escenario `mid` (25 pb por lado); `epoch` y `today` = régimen de ITF.",
        "",
        "| señal | h | n | ventaja bruta anual | t | neta epoch/mid | neta today/mid | rotación anual | break-even sin ITF (pb) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in SIGNALS:
        for h in hs:
            sel = net.filter((pl.col("signal") == s) & (pl.col("horizon") == h))
            if sel.is_empty():
                continue
            r = sel.row(0, named=True)
            be = r["breakeven_vs_ref_bps/none"]
            out.append(
                f"| {NAMES[s]} | {h} | {r['n_periods']} | {_pct(r['gross_excess_ann'])} | {_f(r['gross_excess_t'], 2)} | "
                f"{_pct(r['net_excess_ann/epoch/mid'])} | {_pct(r['net_excess_ann/today/mid'])} | {_f(r['turnover_oneway_per_year'], 2)} | "
                f"{'sin límite' if be == float('inf') else _f(be, 0)} |"
            )
    out += [
        "",
        "## Qué no se puede concluir",
        "",
        "- El MDE de cada celda supera el efecto de interés (0,05) salvo contrastes pareados; un `p` grande es ausencia de evidencia, no de señal.",
        '- h30 y h182 son **exploratorios** (ADR 0050): se entrenaron porque MH-2 los declara viables (≥ 10 ventanas) y la baja volatilidad conserva colchón de coste en MH-3 (a h182 el colchón es estrecho: ver break-even de la tabla de cartera, ADR 0060); no pueden decir "supera a la referencia".',
        "- El máx-t usa 4 horizontes por señal (familia pre-registrada); las 4 señales y los costes no se corrigen entre sí. Con meses como unidad y ~190 meses, a h365 solo hay ~13 ventanas independientes: el máx-t es aproximado.",
        f"- {survivorship}: sin deslistadas sin precio; los cuatro horizontes comparten ciclo y datos, así que la curva no es evidencia independiente por horizonte.",
        "- Costes y ITF son supuestos (ADR 0028, 0047).",
        "",
    ]
    return "\n".join(out)


def run(
    run_dirs: dict[int, Path], interim_dir: Path, out_dir: Path, hashes: dict[int, dict[str, Any]],
    n_perm: int = 1000, n_boot: int = 2000, seed: int = significance.DEFAULT_SEED,
    config_dir: Path = CONFIG_DIR, now: dt.date | None = None,
    label: str = "IBEX", step: str = "MH-4", survivorship: str = SURV, cand_note: str | None = None,
) -> Path:  # fmt: skip
    pre = load_signed(config_dir)
    load_phase2(config_dir)
    hz = horizons_cfg.load(config_dir)
    roles = {h: hz.spec(h).role for h in run_dirs}
    panels = load_panels(run_dirs)
    res = evaluate(panels, pre, n_perm, n_boot, seed)
    net = net_table(panels, interim_dir, pre)
    metas = {
        h: json.loads((d / "run.json").read_text(encoding="utf8"))["meta"]
        for h, d in run_dirs.items()
    }
    inter = json.loads((interim_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    cfg = {"code_version": CODE_VERSION, "signals": list(SIGNALS), "n_perm": n_perm, "n_boot": n_boot, "seed": seed,
           "run_hashes": {str(h): metas[h]["config_hash"] for h in sorted(metas)}}  # fmt: skip
    meta = {
        "interim_hash": inter["interim_hash"], "git_commit": metas[min(metas)]["git_commit"],
        "config_hash": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16],
        "date": (now or dt.datetime.now(dt.UTC).date()).isoformat(), "final_test_opened": False,
        "survivorship_bias": True, "hashes": {str(h): hashes[h] for h in hashes},
    }  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "informe.md").write_text(
        render(res, net, meta, roles, label, step, survivorship, cand_note), encoding="utf8"
    )
    net.write_csv(out_dir / "cartera_neta.csv")
    rows = []
    for c in res["cells"].values():
        j = res["joint"][c["signal"]]
        i = j["horizons"].index(c["horizon"])
        sub = c.get("subsample", {})
        rows.append({"signal": c["signal"], "horizon": c["horizon"], "role": roles[c["horizon"]],
                     "mean_ic": sub.get("mean_ic"), "p_primary": sub.get("p_primary"),
                     "p_maxt": j["p_maxt"][i], "p_holm": j["p_holm"][i], "mde": c.get("mde"), "label": c.get("label")})  # fmt: skip
    pl.DataFrame(rows).write_csv(out_dir / "curva.csv")
    (out_dir / "run.json").write_text(
        json.dumps(
            {"meta": meta, "config": cfg, "joint": res["joint"]},
            indent=2,
            sort_keys=True,
            default=str,
        ),
        encoding="utf8",
    )
    return out_dir
