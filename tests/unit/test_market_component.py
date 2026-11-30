"""Componente de mercado: media expansiva de y_med solo con etiquetas maduras (ADR 0029)."""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.transform import market

D = dt.date


def _rows():
    return pl.DataFrame(
        {
            "date": [D(2020, 1, 1), D(2020, 1, 8), D(2020, 1, 15)],
            "label_end_date": [D(2020, 4, 1), D(2020, 4, 8), D(2020, 4, 15)],
            "y_med": [0.10, 0.20, -0.30],
        }
    )


def test_mean_uses_only_matured_labels_by_hand():
    out = market.expanding_market_component(
        _rows(), [D(2020, 3, 31), D(2020, 4, 1), D(2020, 4, 10), D(2020, 4, 15), D(2021, 1, 1)]
    )
    assert out["n_dates"].to_list() == [0, 1, 2, 3, 3]
    assert out["market_component"][0] is None
    assert out["market_component"][1] == pytest.approx(0.10)
    assert out["market_component"][2] == pytest.approx(0.15)
    assert out["market_component"][3] == pytest.approx((0.10 + 0.20 - 0.30) / 3)


def test_empty_rows_give_null():
    empty = _rows().clear()
    out = market.expanding_market_component(empty, [D(2020, 6, 1)])
    assert out["market_component"][0] is None and out["n_dates"][0] == 0


def test_mature_rows_one_per_date_and_drop_nulls():
    t = pl.DataFrame(
        {
            "date": [D(2020, 1, 1)] * 3 + [D(2020, 1, 8)],
            "label_end_date": [D(2020, 4, 1)] * 3 + [None],
            "y_med": [0.1] * 3 + [0.2],
        }
    )
    r = market.mature_market_rows(t)
    assert r.height == 1 and r["date"][0] == D(2020, 1, 1)
