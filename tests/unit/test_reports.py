"""CV-11: diagnósticos del informe del corte vertical (valores conocidos, sin entrenar)."""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl

from stockpredictor.evaluation import reports as rp


def _run(chosen: list[float]) -> dict:
    grid = [0.01, 1.0, 100.0, 10000.0]
    folds = []
    for i, a in enumerate(chosen):
        folds.append(
            {
                "fold": i, "alpha": a,
                "alpha_scores": {str(g): 0.01 * (k + 1) for k, g in enumerate(grid)},
                "coef": [1.0, -1.0, 0.5, 0.0],
            }
        )  # fmt: skip
    return {"folds": folds, "config": {"alpha_grid": grid, "features": ["a", "b", "c", "d"]}}


def test_alpha_edges_and_monotone() -> None:
    d = rp.alpha_diagnostics(_run([10000.0, 10000.0, 100.0, 0.01]))
    assert d["n_top_edge"] == 2 and d["n_ge_1000"] == 2 and d["n_low_edge"] == 1
    assert d["n_monotone"] == 4  # curvas estrictamente crecientes en alfa
    assert abs(d["range_median"] - 0.03) < 1e-12
    assert abs(d["cosine_median"] - 1.0) < 1e-12  # mismos coeficientes en todos los folds
    assert d["coef_sign_share"][1] == 1.0


def test_feature_correlations_known_pair() -> None:
    rng = np.random.default_rng(0)
    n_dates, n = 40, 30
    rows = []
    for t in range(n_dates):
        base = rng.permutation(n) / n - 0.5
        noise = rng.permutation(n) / n - 0.5
        cols = {c: rng.permutation(n) / n - 0.5 for c in rp.RANK_COLS}
        cols[rp.RANK_COLS[0]] = base
        cols[rp.RANK_COLS[1]] = base  # idénticas: r = 1
        cols[rp.RANK_COLS[2]] = 0.5 * base + 0.5 * noise
        rows.append(
            pl.DataFrame({"date": [dt.date(2020, 1, 1) + dt.timedelta(days=t)] * n, **cols})
        )
    c = rp.feature_correlations(pl.concat(rows))
    m = np.array(c["pooled"])
    assert abs(m[0, 1] - 1.0) < 1e-9
    assert 0.5 < m[0, 2] < 0.95
    assert abs(m[0, 3]) < 0.2
    assert c["pairs_ge_08"][0][2] > 0.99
    assert c["vif"][rp.RANK_COLS[0]] > 10  # colinealidad casi perfecta: VIF alto


def test_ols_and_bootstrap_indices() -> None:
    x = np.arange(20, dtype=float)
    y = 2.0 + 3.0 * x
    coef = rp._ols(y, x.reshape(-1, 1))
    assert np.allclose(coef, [2.0, 3.0])
    idx = rp._boot_idx(20, 50, 1)
    assert idx.shape == (50, 20) and idx.min() >= 0 and idx.max() < 20
    assert np.array_equal(idx, rp._boot_idx(20, 50, 1))  # determinista con la semilla


def test_archive_status(tmp_path) -> None:
    d = tmp_path / "decision_date=2026-11-27"
    d.mkdir()
    pl.DataFrame(
        {
            "decision_date": [dt.date(2026, 11, 27)] * 3, "horizon_days": [90, 90, 365],
            "prediction_status": ["pending"] * 3,
            "label_end_date": [dt.date(2027, 3, 1)] * 2 + [dt.date(2027, 11, 30)],
            "model_id": ["m"] * 3,
        }
    ).write_parquet(d / "p.parquet")  # fmt: skip
    s = rp.archive_status(tmp_path, dt.date(2026, 11, 29))
    assert s["n_dates"] == 1 and s["rows"] == 3 and s["matured_by_today"] == 0
    assert rp.archive_status(tmp_path / "vacio", dt.date(2026, 11, 29))["rows"] == 0
