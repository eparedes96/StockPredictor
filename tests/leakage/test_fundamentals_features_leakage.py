"""Anti-fuga de las features de fundamentales (FS-4): alineación + ratios de punta a punta."""

import datetime as dt
import inspect

import polars as pl
import pytest

from stockpredictor.features import fundamentals as ff
from stockpredictor.transform import fundamentals as fu

pytestmark = pytest.mark.leakage
D = dt.date


def _sessions():
    days = pl.date_range(D(2018, 1, 1), D(2024, 12, 31), "1d", eager=True)
    return days.filter(days.dt.weekday() <= 5).to_list()


def _reported(shift_late=0.0):
    rows = []
    for y in range(2018, 2024):
        for ptype, end, av, mult in (
            ("half_year", D(y, 6, 30), D(y, 8, 20), 1),
            ("year", D(y, 12, 31), D(y + 1, 3, 10), 2),
        ):
            start = D(y, 1, 1) if ptype == "year" else D(y, 1, 1)
            for concept, base in (
                ("net_income", 10.0), ("revenue", 100.0), ("operating_cash_flow", 12.0),
                ("total_assets", 500.0), ("equity", 200.0), ("financial_debt", 90.0),
            ):  # fmt: skip
                v = base * (
                    mult if concept in ("net_income", "revenue", "operating_cash_flow") else 1
                )
                if y >= 2022 and ptype == "year":
                    v += shift_late  # solo cifras publicadas desde marzo de 2023
                rows.append(
                    {
                        "company_id": "a", "scope": "consolidated", "concept": concept,
                        "version": 0, "value": v * (1 + 0.01 * y % 7), "value_status": "ok",
                        "available_at": av, "available_at_estimated": False,
                        "is_test_data": False, "period_start": start, "period_end": end,
                        "period_type": ptype,
                    }
                )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"value": pl.Float64})


def _features(rep):
    dates = pl.date_range(D(2019, 1, 7), D(2024, 6, 28), "1w", eager=True).to_list()
    keys = pl.DataFrame({"company_id": ["a"] * len(dates), "date": dates})
    al = fu.align_fundamentals(rep, keys, _sessions(), fu.AlignParams(400))
    return ff.fundamental_features(al, set())


def test_future_filing_does_not_change_past_features():
    base = _features(_reported())
    changed = _features(_reported(shift_late=1000.0))
    cut = D(
        2023, 3, 10
    )  # primera publicación alterada (anual 2022); vale desde la sesión siguiente
    assert base.filter(pl.col("date") <= cut).equals(changed.filter(pl.col("date") <= cut))
    assert not base.filter(pl.col("date") > cut).equals(changed.filter(pl.col("date") > cut))


def test_features_module_has_no_date_joins():
    src = inspect.getsource(ff)
    for banned in ("join_asof", "merge_asof", "forward_fill", "fill_null(strategy"):
        assert banned not in src
