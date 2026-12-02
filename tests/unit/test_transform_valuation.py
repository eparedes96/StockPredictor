"""Alineación de acciones, cierre real y dividendos (ADR 0065)."""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from stockpredictor.transform import valuation as tv

D = dt.date
PARAMS = tv.ValuationParams(max_staleness_days=400, dividend_window_days=365, allow_test_data=True)


def sessions() -> list[dt.date]:
    days = pl.date_range(D(2023, 1, 2), D(2025, 12, 31), "1d", eager=True)
    return days.filter(days.dt.weekday() <= 5).to_list()


def shares(rows: list[dict]) -> pl.DataFrame:  # type: ignore[type-arg]
    base = {"as_of_date": None, "available_at_estimated": False, "is_test_data": False}
    return pl.DataFrame(
        [{**base, **r} for r in rows],
        schema_overrides={"as_of_date": pl.Date, "available_at_estimated": pl.Boolean},
    )


def keys(cid: str, dates: list[dt.date]) -> pl.DataFrame:
    return pl.DataFrame({"company_id": cid, "date": dates})


def ev(rows: list[tuple]) -> pl.DataFrame:  # type: ignore[type-arg]
    return pl.DataFrame(
        {
            "company_id": [r[0] for r in rows],
            "date": [r[1] for r in rows],
            "event_kind": [r[2] for r in rows],
            "ratio": [r[3] for r in rows],
            "amount": [r[4] for r in rows],
        },
        schema_overrides={"ratio": pl.Float64, "amount": pl.Float64},
    )


def test_shares_valid_from_next_session_and_latest_known() -> None:
    sh = shares(
        [
            {"company_id": "a", "available_at": D(2024, 2, 20), "shares": 100.0},
            {"company_id": "a", "available_at": D(2024, 8, 20), "shares": 110.0},
        ]
    )
    k = keys("a", [D(2024, 2, 19), D(2024, 2, 20), D(2024, 2, 21), D(2024, 8, 20), D(2024, 8, 21)])
    out = tv.align_shares(sh, k, sessions(), None, PARAMS)
    assert out["shares_asof"].to_list() == [None, None, 100.0, 100.0, 110.0]
    assert out["shares_status"].to_list() == ["no_shares", "no_shares", "ok", "ok", "ok"]
    assert out["shares_age_days"].to_list()[2] == 1


def test_shares_stale_after_max_staleness() -> None:
    sh = shares([{"company_id": "a", "available_at": D(2024, 1, 10), "shares": 100.0}])
    k = keys("a", [D(2025, 2, 14), D(2025, 2, 17)])  # 401 y 404 días
    out = tv.align_shares(sh, k, sessions(), None, PARAMS)
    assert out["shares_status"].to_list() == ["shares_stale", "shares_stale"]
    assert out["shares_asof"].null_count() == 2
    assert out["shares_available_at"].to_list() == [D(2024, 1, 10)] * 2  # se informa aunque caduque


def test_shares_adjusted_only_by_splits_up_to_t() -> None:
    sh = shares(
        [
            {
                "company_id": "a",
                "available_at": D(2024, 2, 20),
                "shares": 100.0,
                "as_of_date": D(2023, 12, 31),
            }
        ]
    )
    events = ev(
        [("a", D(2024, 3, 11), "split", 2.0, None), ("a", D(2024, 9, 2), "split", 3.0, None)]
    )
    k = keys("a", [D(2024, 3, 8), D(2024, 3, 11), D(2024, 9, 1), D(2024, 9, 2)])
    out = tv.align_shares(sh, k, sessions(), events, PARAMS)
    assert out["shares_asof"].to_list() == [100.0, 200.0, 200.0, 600.0]


def test_split_before_as_of_date_is_not_applied_again() -> None:
    sh = shares(
        [
            {
                "company_id": "a",
                "available_at": D(2024, 8, 20),
                "shares": 500.0,
                "as_of_date": D(2024, 6, 30),
            }
        ]
    )
    events = ev([("a", D(2024, 3, 11), "split", 5.0, None)])
    out = tv.align_shares(sh, keys("a", [D(2024, 9, 2)]), sessions(), events, PARAMS)
    assert out["shares_asof"].to_list() == [500.0]


def test_shares_isolated_by_company_and_order_kept() -> None:
    sh = shares(
        [
            {"company_id": "a", "available_at": D(2024, 2, 20), "shares": 100.0},
            {"company_id": "b", "available_at": D(2024, 2, 20), "shares": 7.0},
        ]
    )
    k = pl.DataFrame(
        {"company_id": ["b", "a", "b"], "date": [D(2024, 3, 1), D(2024, 3, 1), D(2024, 1, 2)]}
    )
    out = tv.align_shares(sh, k, sessions(), None, PARAMS)
    assert out["company_id"].to_list() == ["b", "a", "b"]
    assert out["shares_asof"].to_list() == [7.0, 100.0, None]


def test_test_data_rejected_unless_allowed() -> None:
    sh = shares(
        [{"company_id": "a", "available_at": D(2024, 2, 20), "shares": 1.0, "is_test_data": True}]
    )
    strict = tv.ValuationParams(400, 365, allow_test_data=False)
    with pytest.raises(ValueError, match="prueba"):
        tv.align_shares(sh, keys("a", [D(2024, 3, 1)]), sessions(), None, strict)


def test_reconstruct_close_raw_inverts_split_adjustment() -> None:
    px = pl.DataFrame(
        {
            "company_id": "a",
            "date": [D(2024, 3, 8), D(2024, 3, 11), D(2024, 9, 2), D(2024, 9, 3)],
            "close_split_adjusted": [10.0, 10.0, 10.0, 10.0],
        }
    )
    events = ev(
        [("a", D(2024, 3, 11), "split", 2.0, None), ("a", D(2024, 9, 2), "split", 3.0, None)]
    )
    out = tv.reconstruct_close_raw(px, events)
    # antes de ambos splits ×6; entre ellos ×3; el día ex ya está en la base nueva
    assert out["close_raw"].to_list() == [60.0, 30.0, 10.0, 10.0]
    assert set(out["close_raw_origin"]) == {"reconstructed"}


def test_reconstruct_accepts_interim_split_ratio_text() -> None:
    px = pl.DataFrame({"company_id": "a", "date": [D(2024, 3, 8)], "close_split_adjusted": [10.0]})
    events = pl.DataFrame(
        {
            "company_id": ["a"],
            "date": [D(2024, 3, 11)],
            "event_kind": ["split"],
            "split_ratio": ["4:1"],
        }
    )
    assert tv.reconstruct_close_raw(px, events)["close_raw"].to_list() == [40.0]


def test_close_raw_with_origin_prefers_observed() -> None:
    px = pl.DataFrame(
        {
            "company_id": "a",
            "date": [D(2024, 3, 8), D(2024, 3, 11)],
            "close_split_adjusted": [10.0, 10.0],
            "close_raw": [99.0, None],
        }
    )
    events = ev([("a", D(2024, 12, 2), "split", 2.0, None)])
    off = tv.close_raw_with_origin(px, events, reconstruct=False)
    assert off["close_raw"].to_list() == [99.0] and off["close_raw_origin"].to_list() == [
        "observed"
    ]
    on = tv.close_raw_with_origin(px, events, reconstruct=True)
    assert on["close_raw"].to_list() == [99.0, 20.0]
    assert on["close_raw_origin"].to_list() == ["observed", "reconstructed"]


def test_dividends_ttm_window_and_future_excluded() -> None:
    events = ev(
        [
            ("a", D(2023, 6, 1), "dividend", None, 0.1),
            ("a", D(2023, 12, 1), "dividend", None, 0.2),
            ("a", D(2024, 6, 3), "dividend", None, 0.3),
            ("a", D(2025, 1, 2), "dividend", None, 9.0),
        ]
    )
    k = keys("a", [D(2024, 6, 2), D(2024, 6, 3), D(2024, 6, 4), D(2024, 12, 2)])
    out = tv.dividends_ttm(events, k, 365)
    # 2024-06-02: (2023-06-02, 2024-06-02] contiene 0,2; el de 2023-06-01 ya salió
    assert [round(x, 6) for x in out["dividends_ttm"].to_list()] == [0.2, 0.5, 0.5, 0.3]


def test_dividends_ttm_zero_with_events_and_null_without() -> None:
    k = keys("b", [D(2024, 6, 3)])
    with_events = ev([("a", D(2024, 1, 2), "dividend", None, 1.0)])
    assert tv.dividends_ttm(with_events, k, 365)["dividends_ttm"].to_list() == [0.0]
    assert tv.dividends_ttm(None, k, 365)["dividends_ttm"].to_list() == [None]


def test_load_params_reads_signed_config() -> None:
    p = tv.load_params()
    assert (p.max_staleness_days, p.dividend_window_days, p.allow_test_data) == (400, 365, False)
