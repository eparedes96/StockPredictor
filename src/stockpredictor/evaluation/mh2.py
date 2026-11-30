"""MH-2: potencia medida a h30 y h182 con el código de P1-0 (plan fase 2, ADR 0050).

Reutiliza ``p1_0.run`` con horizontes {30, 90, 182, 365}. h90 y h365 deben reproducir el
informe de P1-0 (``reproduction.csv``); h30 y h182 son exploratorios (ADR 0050).
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from stockpredictor.evaluation import p1_0

HORIZONS = (30, 90, 182, 365)
FREQUENCY = {30: "weekly", 90: "weekly", 182: "monthly", 365: "monthly"}
KEYS = ["horizon", "train_years", "signal"]
COMPARE = ["n_dates", "n_sub", "mean_ic_all", "sd_ic", "se", "mde_t"]


def params(n_perm: int, seed: int) -> p1_0.Params:
    return p1_0.Params.from_configs(
        horizons=HORIZONS, frequency=FREQUENCY, n_perm=n_perm, seed=seed
    )


def reproduction(res: p1_0.Results, baseline_dir: Path, tol: float = 1e-9) -> pl.DataFrame:
    """Compara h90 y h365 con ``rankic_mde.csv`` y ``n_eff.csv`` de P1-0."""
    base = pl.read_csv(baseline_dir / "rankic_mde.csv").filter(pl.col("horizon").is_in([90, 365]))
    new = res.signals.filter(pl.col("horizon").is_in([90, 365]))
    j = base.join(new, on=KEYS, suffix="_new", how="full", coalesce=True)
    rows = []
    for r in j.iter_rows(named=True):
        diffs = [
            abs(float(r[c]) - float(r[f"{c}_new"]))
            if r[c] is not None and r[f"{c}_new"] is not None
            else float("inf")
            for c in COMPARE
        ]
        rows.append({k: r[k] for k in KEYS} | {"max_abs_diff": max(diffs), "ok": max(diffs) <= tol})
    nb = pl.read_csv(baseline_dir / "n_eff.csv").filter(pl.col("horizon").is_in([90, 365]))
    nn = res.n_eff.filter(pl.col("horizon").is_in([90, 365]))
    jn = nb.join(nn, on=["horizon", "train_years", "reserved_block"], suffix="_new")
    for r in jn.iter_rows(named=True):
        d = abs(float(r["n_eff"]) - float(r["n_eff_new"]))
        rows.append(
            {"horizon": r["horizon"], "train_years": r["train_years"],
             "signal": f"n_eff(reserved={r['reserved_block']})", "max_abs_diff": d, "ok": d <= tol}
        )  # fmt: skip
    return pl.DataFrame(rows)
