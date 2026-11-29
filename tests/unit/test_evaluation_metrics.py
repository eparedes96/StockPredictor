import datetime as dt
import math

import numpy as np
import polars as pl
import pytest
from scipy import stats

from eval_synthetic import make_eval_panel
from stockpredictor.evaluation import metrics

D = dt.date


def test_rank_ic_matches_scipy_with_ties_and_target_choice():
    df = pl.DataFrame(
        {
            "date": [D(2024, 1, 5)] * 12 + [D(2024, 1, 12)] * 12,
            "y_cs": [1.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0] * 2,
            "y": [3.0, 1.0, 1.0, 2.0, 5.0, 4.0, 4.0, 7.0, 6.0, 9.0, 8.0, 10.0] * 2,
            "s": [12.0, 1.0, 5.0, 2.0, 5.0, 4.0, 4.0, 7.0, 6.0, 9.0, 8.0, 10.0, 1.0, 2.0, 3.0,
                  4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0],
        }
    )  # fmt: skip
    got = metrics.rank_ic_by_date(df, "s", 10)
    assert got.height == 2
    first = df.filter(pl.col("date") == D(2024, 1, 5))
    assert got["ic"][0] == pytest.approx(stats.spearmanr(first["s"], first["y_cs"])[0])
    second = df.filter(pl.col("date") == D(2024, 1, 12))
    assert got["ic"][1] == pytest.approx(stats.spearmanr(second["s"], second["y_cs"])[0])
    alt = metrics.rank_ic_by_date(df, "s", 10, target="y")
    assert alt["ic"][0] == pytest.approx(stats.spearmanr(first["s"], first["y"])[0])


def test_rank_ic_drops_small_and_constant_dates_and_nulls():
    df = pl.DataFrame(
        {
            "date": [D(2024, 1, 5)] * 4 + [D(2024, 1, 12)] * 12,
            "y_cs": [1.0, 2.0, 3.0, 4.0] + [float(i) for i in range(12)],
            "s": [1.0, 2.0, 3.0, 4.0] + [1.0] * 12,  # segunda fecha: señal constante
        }
    )
    assert metrics.rank_ic_by_date(df, "s", 10).is_empty()
    df2 = df.with_columns(s=pl.when(pl.col("date") == D(2024, 1, 12)).then(pl.col("y_cs")))
    got = metrics.rank_ic_by_date(df2, "s", 10)  # nulos fuera de la primera fecha
    assert got.height == 1 and got["date"][0] == D(2024, 1, 12) and got["ic"][0] == 1.0


def test_error_metrics_known_values():
    y = np.array([1.0, 2.0, 3.0, np.nan])
    p = np.array([1.0, 3.0, 5.0, 1.0])
    assert metrics.rmse(y, p) == pytest.approx(math.sqrt((0 + 1 + 4) / 3))
    assert metrics.mae(y, p) == pytest.approx(1.0)
    assert math.isnan(metrics.rmse(np.array([np.nan]), np.array([1.0])))
    with pytest.raises(ValueError):
        metrics.rmse(np.array([1.0]), np.array([1.0, 2.0]))


def test_oos_r2_known_values():
    y = np.array([1.0, 2.0, 3.0, 4.0])
    bench = np.array([2.5] * 4)
    assert metrics.oos_r2(y, y, bench) == pytest.approx(1.0)
    assert metrics.oos_r2(y, bench, bench) == pytest.approx(0.0)
    worse = np.array([0.0, 0.0, 0.0, 0.0])
    sse = ((y - worse) ** 2).sum()
    sse_b = ((y - bench) ** 2).sum()
    assert metrics.oos_r2(y, worse, bench) == pytest.approx(1 - sse / sse_b)
    assert math.isnan(metrics.oos_r2(y, y, y))  # referencia perfecta: SSE_b = 0


def test_expanding_mean_uses_only_mature_labels():
    dates = pl.DataFrame(
        {
            "date": [D(2024, 1, 1), D(2024, 1, 8), D(2024, 1, 15), D(2024, 1, 22)],
            "label_end_date": [D(2024, 1, 10), D(2024, 1, 17), D(2024, 1, 24), D(2024, 1, 31)],
            "value": [1.0, 3.0, 5.0, 7.0],
        }
    )
    got = metrics.expanding_mean_benchmark(dates)
    b = got["benchmark"].to_list()
    assert math.isnan(b[0]) and math.isnan(b[1])  # ninguna etiqueta madura antes del 10-ene
    assert b[2] == pytest.approx(1.0)  # solo la del 1-ene (fin 10) y la del 8-ene (fin 17 > 15)
    assert b[3] == pytest.approx(2.0)  # fin 10 y fin 17 <= 22
    assert got["n_mature"].to_list() == [0, 0, 1, 2]


def test_expanding_mean_ignores_future_values():
    p = make_eval_panel(n_dates=60, n_names=5)
    per = (
        p.group_by("date")
        .agg(pl.col("label_end_date").first(), v=pl.col("y").median())
        .sort("date")
    )
    base = metrics.expanding_mean_benchmark(per.rename({"v": "value"}))
    cut = 30
    per2 = per.with_columns(
        v=pl.when(pl.int_range(pl.len()) >= cut).then(pl.col("v") + 100.0).otherwise(pl.col("v"))
    )
    alt = metrics.expanding_mean_benchmark(per2.rename({"v": "value"}))
    # etiquetas de las fechas >= cut terminan después de la fecha cut + 13 semanas
    horizon_ok = per["date"].to_list()[: cut + 12]
    a = base.filter(pl.col("date").is_in(horizon_ok)).sort("date")["benchmark"]
    b = alt.filter(pl.col("date").is_in(horizon_ok)).sort("date")["benchmark"]
    assert a.fill_nan(None).equals(b.fill_nan(None))
