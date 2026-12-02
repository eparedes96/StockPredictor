"""Anti-fuga de las valoraciones (ADR 0065): el futuro no cambia las filas pasadas."""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from stockpredictor.transform import valuation as tv

pytestmark = pytest.mark.leakage
D = dt.date
PARAMS = tv.ValuationParams(max_staleness_days=400, dividend_window_days=365, allow_test_data=True)
DAYS = pl.date_range(D(2023, 1, 2), D(2025, 12, 31), "1d", eager=True)
SESSIONS = DAYS.filter(DAYS.dt.weekday() <= 5).to_list()
KEYS = pl.DataFrame(
    {"company_id": "a", "date": [d for d in SESSIONS if D(2024, 1, 1) <= d <= D(2025, 6, 30)]}
)
CUT = D(2024, 9, 30)


def shares(rows: list[tuple[dt.date, float]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": "a",
            "available_at": [r[0] for r in rows],
            "shares": [r[1] for r in rows],
            "as_of_date": [None] * len(rows),
            "available_at_estimated": [False] * len(rows),
            "is_test_data": [False] * len(rows),
        },
        schema_overrides={"as_of_date": pl.Date},
    )


def events(rows: list[tuple[dt.date, str, float | None, float | None]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": "a",
            "date": [r[0] for r in rows],
            "event_kind": [r[1] for r in rows],
            "ratio": [r[2] for r in rows],
            "amount": [r[3] for r in rows],
        },
        schema_overrides={"ratio": pl.Float64, "amount": pl.Float64},
    )


BASE_SH = [(D(2024, 2, 20), 100.0), (D(2024, 8, 20), 110.0)]
BASE_EV = [(D(2024, 3, 11), "split", 2.0, None), (D(2024, 5, 6), "dividend", None, 0.3)]


def past(df: pl.DataFrame) -> pl.DataFrame:
    return df.filter(pl.col("date") <= CUT)


def test_future_shares_row_does_not_change_past_alignment() -> None:
    a = tv.align_shares(shares(BASE_SH), KEYS, SESSIONS, None, PARAMS)
    b = tv.align_shares(shares([*BASE_SH, (D(2024, 10, 15), 9999.0)]), KEYS, SESSIONS, None, PARAMS)
    assert past(a).equals(past(b))
    assert not a.equals(b)


def test_restated_shares_enter_only_from_their_own_availability() -> None:
    a = tv.align_shares(shares(BASE_SH), KEYS, SESSIONS, None, PARAMS)
    b = tv.align_shares(shares([*BASE_SH, (D(2024, 12, 2), 1.0)]), KEYS, SESSIONS, None, PARAMS)
    assert a.filter(pl.col("date") <= D(2024, 12, 2)).equals(
        b.filter(pl.col("date") <= D(2024, 12, 2))
    )


def test_future_split_does_not_change_past_shares() -> None:
    """Error clásico: ajustar el recuento con splits que aún no habían ocurrido en ``t``."""
    a = tv.align_shares(shares(BASE_SH), KEYS, SESSIONS, events(BASE_EV), PARAMS)
    future = [*BASE_EV, (D(2025, 3, 3), "split", 10.0, None)]
    b = tv.align_shares(shares(BASE_SH), KEYS, SESSIONS, events(future), PARAMS)
    cutoff = D(2025, 3, 2)
    assert a.filter(pl.col("date") <= cutoff).equals(b.filter(pl.col("date") <= cutoff))
    assert not a.equals(b)


def test_future_dividend_and_split_do_not_change_past_dividends_or_close_raw() -> None:
    k = KEYS
    a = tv.dividends_ttm(events(BASE_EV), k, 365)
    b = tv.dividends_ttm(events([*BASE_EV, (D(2025, 2, 3), "dividend", None, 5.0)]), k, 365)
    assert a.filter(pl.col("date") < D(2025, 2, 3)).equals(b.filter(pl.col("date") < D(2025, 2, 3)))
    # el cierre reconstruido de una sesión pasada sí depende de splits posteriores (invierte el
    # ajuste del proveedor), pero nunca de eventos que no son splits
    px = pl.DataFrame({"company_id": "a", "date": [D(2024, 1, 3)], "close_split_adjusted": [10.0]})
    r1 = tv.reconstruct_close_raw(px, events(BASE_EV))
    r2 = tv.reconstruct_close_raw(px, events([*BASE_EV, (D(2025, 2, 3), "dividend", None, 5.0)]))
    assert r1.equals(r2)


def test_features_row_depends_only_on_its_own_inputs() -> None:
    from stockpredictor.features import valuation as fv

    def frame(close_after: float) -> pl.DataFrame:
        dates = [D(2024, 6, 3), D(2024, 6, 4)]
        return pl.DataFrame(
            {
                "company_id": "a", "date": dates, "has_report": True, "is_stale": False,
                "net_income_ttm": 5.0, "revenue_ttm": 50.0, "equity_t0": 25.0,
                "net_income_ttm_status": "ok", "revenue_ttm_status": "ok",
                "equity_t0_status": "ok", "shares_asof": 100.0, "shares_status": "ok",
                "close_raw": [10.0, close_after], "close_split_adjusted": [10.0, close_after],
                "dividends_ttm": 0.1,
            }
        )  # fmt: skip

    a = fv.valuation_features(frame(11.0), set())
    b = fv.valuation_features(frame(1e6), set())
    assert a.head(1).equals(b.head(1))
    assert not a.equals(b)
