"""Fórmulas de las técnicas con valores calculados a mano, escala, ventana finita y sin inf."""

import datetime as dt
import math

import numpy as np
import polars as pl
import pytest

from stockpredictor.evaluation import panel as pn
from stockpredictor.features import baselines, technical
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.transform.panel import sessions_table

D = dt.date


def _prices(values, company="a", start=None):
    start = start or D(2020, 1, 1)
    dates = [start + dt.timedelta(days=i) for i in range(len(values))]
    return pl.DataFrame(
        {"company_id": company, "date": dates, "adj_close": [float(v) for v in values]}
    )


def _table(prices, **kw):
    s = sessions_table(prices)
    return technical.feature_table(prices, s, **kw).sort("company_id", "si")


def test_registry_has_the_eight_features_and_matches_code():
    reg = technical.load_registry()
    assert tuple(reg) == technical.TECHNICAL_FEATURES
    assert technical.window_min_coverage() == 0.80
    assert technical.min_obs(60, 0.8) == 48 and technical.min_obs(20, 0.8) == 16
    assert technical.min_obs(50, 0.8) == 40 and technical.min_obs(200, 0.8) == 160


def test_ret_and_momentum_by_hand():
    px = [100.0 * (1.01**i) for i in range(300)]
    t = _table(_prices(px))
    i = 299
    row = t.row(i, named=True)
    assert row["ret_21d"] == pytest.approx(21 * math.log(1.01))
    assert row["ret_63d"] == pytest.approx(63 * math.log(1.01))
    assert row["ret_126d"] == pytest.approx(126 * math.log(1.01))
    # momentum_12_1 = ln(P[t-21] / P[t-252])
    assert row["momentum_12_1"] == pytest.approx((252 - 21) * math.log(1.01))
    assert t["ret_21d"][:21].null_count() == 21  # warm-up
    assert t["momentum_12_1"][:252].null_count() == 252


def test_vol_and_dist_ma_by_hand():
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, 300)
    px = 50 * np.exp(np.cumsum(r))
    t = _table(_prices(px))
    row = t.row(299, named=True)
    assert row["vol_20"] == pytest.approx(np.std(r[-20:], ddof=1))
    assert row["vol_60"] == pytest.approx(np.std(r[-60:], ddof=1))
    assert row["dist_ma_50"] == pytest.approx(px[-1] / px[-50:].mean() - 1)
    assert row["dist_ma_200"] == pytest.approx(px[-1] / px[-200:].mean() - 1)


def test_min_coverage_threshold_for_vol():
    # 59 sesiones de histórico -> vol_60 necesita 48 retornos válidos: primera fila válida i=48
    t = _table(_prices(np.linspace(10, 20, 100)))
    assert t["vol_60"][47] is None and t["vol_60"][48] is not None
    assert t["vol_20"][15] is None and t["vol_20"][16] is not None
    assert t["dist_ma_50"][38] is None and t["dist_ma_50"][39] is not None


def test_gap_nulls_dependent_features_and_is_not_filled():
    px = _prices(np.linspace(10, 30, 300))
    sessions = sessions_table(px)
    gap = px.filter(pl.col("date") != px["date"][100])
    t = technical.feature_table(gap, sessions).sort("si")
    assert t["lp"][100] is None and t["ret_21d"][100] is None
    assert t["dist_ma_50"][100] is None  # sin precio en t no hay distancia
    assert t["ret_21d"][121] is None  # su extremo izquierdo (sesión 100) no existe
    assert t["ret_21d"][120] is not None and t["ret_21d"][122] is not None
    # r1 de las sesiones 100 y 101 nulos: quedan 18 de 20 (>= 16), la ventana sí da valor
    assert t["vol_20"][101] is not None
    # con 5 sesiones sin precio quedan < 16 retornos válidos en la ventana: nulo
    many = px.filter(~pl.col("date").is_in(px["date"][100:105].to_list()))
    t2 = technical.feature_table(many, sessions).sort("si")
    assert t2["vol_20"][110] is None and t2["vol_20"][130] is not None


def test_scale_invariance_of_adj_close():
    syn = make_synthetic(SyntheticSpec(n_companies=4, n_sessions=400, seed=3))
    p = syn.prices.select("company_id", "date", "adj_close")
    a = _table(p)
    b = _table(p.with_columns(pl.col("adj_close") * 1000.0))
    for c in technical.TECHNICAL_FEATURES:
        x, y = a[c].fill_null(-9), b[c].fill_null(-9)
        assert np.allclose(x.to_numpy(), y.to_numpy(), atol=1e-9), c


def test_no_inf_or_nan_in_features():
    syn = make_synthetic(SyntheticSpec(n_companies=5, n_sessions=500, seed=5))
    t = _table(syn.prices.select("company_id", "date", "adj_close"))
    for c in technical.TECHNICAL_FEATURES:
        s = t[c].drop_nulls()
        assert s.is_finite().all(), c


def test_baselines_are_derived_from_technical_features():
    syn = make_synthetic(SyntheticSpec(n_companies=4, n_sessions=400, seed=7))
    p = syn.prices.select("company_id", "date", "adj_close")
    s = sessions_table(p)
    tech = technical.feature_table(p, s).sort("company_id", "si")
    base = baselines.baseline_signals(tech)
    assert base["reversal_1m"].to_list() == [None if v is None else -v for v in tech["ret_21d"]]
    assert base["low_vol_60"].to_list() == [None if v is None else -v for v in tech["vol_60"]]
    assert base["momentum_12_1"].to_list() == tech["momentum_12_1"].to_list()
    assert pn.signal_table(p, s).columns == ["company_id", "si", "date", "lp", *pn.SIGNALS]
