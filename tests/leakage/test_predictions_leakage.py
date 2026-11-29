"""Anti-fuga del archivo de predicciones: datos posteriores a t no alteran la predicción en t."""

import numpy as np
import polars as pl
import pytest

from stockpredictor.inference import baselines as ib
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.transform.panel import sessions_table

SETTINGS = ib.Settings(
    horizons=(90, 365),
    sampling={90: "weekly", 365: "monthly"},
    max_stale_weekdays=3,
    min_members_with_prices=0.8,
    min_names=10,
)


@pytest.fixture(scope="module")
def syn():
    return make_synthetic(SyntheticSpec(n_companies=15, n_sessions=900, seed=3))


def interim(prices):
    return ib.Interim(prices=prices, events=None, interim_hash="h", prices_sha256="a" * 64)


def t_index(prices, k):
    return sessions_table(prices)["date"][k]


def test_prediction_is_independent_of_later_data(syn):
    """Reconstruir una fecha histórica con o sin datos posteriores da lo mismo (sin fuga)."""
    t = t_index(syn.prices, 500)
    full = ib.build_predictions(interim(syn.prices), syn.intervals, t, SETTINGS)
    cut = ib.build_predictions(
        interim(syn.prices.filter(pl.col("date") <= t)), syn.intervals, t, SETTINGS
    )
    cols = ["company_id", "model_id", "horizon_days", "prediction", "prediction_rank"]
    assert full.rows.select(cols).equals(cut.rows.select(cols))
    assert full.rows["made_ex_post"].all() and not cut.rows["made_ex_post"].any()


def test_future_prices_do_not_change_past_predictions(syn):
    t = t_index(syn.prices, 500)
    rng = np.random.default_rng(0)
    noisy = syn.prices.with_columns(
        adj_close=pl.when(pl.col("date") > t)
        .then(pl.col("adj_close") * rng.uniform(0.5, 2.0, syn.prices.height))
        .otherwise(pl.col("adj_close"))
    )
    a = ib.build_predictions(interim(syn.prices), syn.intervals, t, SETTINGS)
    b = ib.build_predictions(interim(noisy), syn.intervals, t, SETTINGS)
    cols = ["company_id", "model_id", "prediction", "prediction_rank"]
    # La señal y el componente de mercado en t solo usan precios hasta t / etiquetas con fin <= t.
    assert a.rows.select(cols).equals(b.rows.select(cols))
