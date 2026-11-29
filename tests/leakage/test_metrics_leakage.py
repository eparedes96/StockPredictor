"""Las métricas por fecha solo usan filas de la propia fecha (CV-7)."""

import polars as pl
import pytest

from eval_synthetic import make_eval_panel
from stockpredictor.evaluation import metrics

pytestmark = pytest.mark.leakage


def test_rank_ic_of_a_date_ignores_other_dates():
    p = make_eval_panel(n_dates=80, n_names=15, rho=0.2, seed=7)
    base = metrics.rank_ic_by_date(p, "signal", 10)
    cut = p["date"].unique().sort()[40]
    altered = p.with_columns(
        y_cs=pl.when(pl.col("date") > cut).then(pl.col("y_cs") * -5 + 1).otherwise(pl.col("y_cs")),
        signal=pl.when(pl.col("date") > cut).then(-pl.col("signal")).otherwise(pl.col("signal")),
    )
    alt = metrics.rank_ic_by_date(altered, "signal", 10)
    a = base.filter(pl.col("date") <= cut).select("date", "ic")
    b = alt.filter(pl.col("date") <= cut).select("date", "ic")
    assert a.height == 41 and a.equals(b)
