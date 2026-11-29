"""Anti-fuga de las técnicas: truncamiento y ventana finita (CV-3)."""

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from stockpredictor.features import technical
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.transform.normalize import rank_normalize
from stockpredictor.transform.panel import sessions_table

pytestmark = pytest.mark.leakage


def _px(seed=2, n=900):
    syn = make_synthetic(SyntheticSpec(n_companies=8, n_sessions=n, seed=seed))
    return syn.prices.select("company_id", "date", "adj_close")


def _table(p, sessions=None):
    s = sessions if sessions is not None else sessions_table(p)
    return technical.feature_table(p, s).sort("company_id", "si")


def test_truncating_panel_at_T_gives_same_rows_up_to_T():
    p = _px()
    full = _table(p)
    dates = sorted(p["date"].unique().to_list())
    cut = dates[600]
    trunc = _table(p.filter(pl.col("date") <= cut))
    ref = full.filter(pl.col("date") <= cut)
    assert_frame_equal(trunc, ref, check_exact=False, abs_tol=1e-12)


def test_changing_future_prices_does_not_change_past_features():
    p = _px()
    dates = sorted(p["date"].unique().to_list())
    t0 = dates[500]
    bumped = p.with_columns(
        pl.when(pl.col("date") > t0)
        .then(pl.col("adj_close") * 3.7)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close")
    )
    a = _table(p).filter(pl.col("date") <= t0)
    b = _table(bumped).filter(pl.col("date") <= t0)
    assert_frame_equal(a, b)


def test_finite_window_trimming_history_does_not_change_value_at_t():
    p = _px(n=1200)
    s = sessions_table(p)
    dates = s["date"].to_list()
    t_idx = 1100
    full = _table(p, s).filter(pl.col("si") == t_idx)
    # recortar el histórico a lookback (252) + margen: el valor en t no cambia
    start = t_idx - 252 - 10
    trimmed_p = p.filter(pl.col("date") >= dates[start])
    t = technical.feature_table(trimmed_p, sessions_table(trimmed_p)).sort("company_id", "si")
    got = t.filter(pl.col("date") == dates[t_idx])
    for c in technical.TECHNICAL_FEATURES:
        assert np.allclose(
            got.sort("company_id")[c].to_numpy(),
            full.sort("company_id")[c].to_numpy(),
            atol=1e-12,
            equal_nan=True,
        ), c


def test_rank_normalization_uses_only_same_date():
    p = _px()
    t = _table(p).filter(pl.col("lp").is_not_null())
    base = rank_normalize(t, ["ret_21d"])
    d0 = sorted(t["date"].unique().to_list())[400]
    perturbed = t.with_columns(
        pl.when(pl.col("date") != d0)
        .then(pl.col("ret_21d") * 5 + 1)
        .otherwise(pl.col("ret_21d"))
        .alias("ret_21d")
    )
    other = rank_normalize(perturbed, ["ret_21d"])
    a = base.filter(pl.col("date") == d0)["ret_21d"].to_list()
    b = other.filter(pl.col("date") == d0)["ret_21d"].to_list()
    assert a == b
