"""Features de valoración (ADR 0065): fórmulas, estados, denominador ≤ 0 y entidades financieras."""

from __future__ import annotations

import datetime as dt
import math

import polars as pl

from stockpredictor.features import valuation as fv

D = dt.date


def row(cid: str = "a", **over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "company_id": cid, "date": D(2024, 6, 3), "has_report": True, "is_stale": False,
        "net_income_ttm": 50.0, "revenue_ttm": 500.0, "equity_t0": 250.0,
        "net_income_ttm_status": "ok", "revenue_ttm_status": "ok", "equity_t0_status": "ok",
        "shares_asof": 100.0, "shares_status": "ok", "close_raw": 10.0,
        "close_split_adjusted": 5.0, "dividends_ttm": 0.25,
    }  # fmt: skip
    base.update(over)
    return base


def run(rows: list[dict[str, object]], financial: set[str] | None = None) -> pl.DataFrame:
    df = pl.DataFrame(rows, infer_schema_length=None)
    for c in (
        "close_raw",
        "shares_asof",
        "equity_t0",
        "net_income_ttm",
        "revenue_ttm",
        "dividends_ttm",
    ):
        df = df.with_columns(pl.col(c).cast(pl.Float64))
    return fv.valuation_features(df, financial or set())


def test_formulas() -> None:
    out = run([row()]).row(0, named=True)
    assert out["market_cap"] == 1000.0
    assert math.isclose(out["log_market_cap"], math.log(1000.0))
    assert out["price_to_book"] == 4.0
    assert out["price_to_sales"] == 2.0
    assert out["price_to_earnings"] == 20.0
    assert out["dividend_yield"] == 0.05
    assert all(out[c] == "ok" for c in fv.STATUS_COLUMNS)


def test_non_positive_denominator_is_null_with_status_never_inf() -> None:
    out = run(
        [row("a", net_income_ttm=-5.0), row("b", equity_t0=0.0), row("c", revenue_ttm=-1.0)]
    ).sort("company_id")
    assert out["price_to_earnings"].to_list()[0] is None
    assert out["price_to_earnings_status"].to_list()[0] == "denominator_non_positive"
    assert out["price_to_book_status"].to_list()[1] == "denominator_non_positive"
    assert out["price_to_sales_status"].to_list()[2] == "denominator_non_positive"
    for f in fv.FEATURE_NAMES:
        assert not out[f].is_infinite().any()
        assert not out[f].is_nan().any()


def test_financial_entity_has_no_price_to_sales() -> None:
    out = run([row("bank")], financial={"bank"}).row(0, named=True)
    assert out["price_to_sales"] is None and out["price_to_sales_status"] == "not_applicable"
    assert out["is_financial"] is True
    assert out["price_to_book"] == 4.0 and out["price_to_earnings"] == 20.0


def test_missing_shares_and_close_raw_block_market_based_only() -> None:
    out = run(
        [
            row("a", shares_asof=None, shares_status="no_shares"),
            row("b", shares_asof=None, shares_status="shares_stale"),
            row("c", close_raw=None),
        ]
    ).sort("company_id")
    for f in ("log_market_cap", "price_to_book", "price_to_sales", "price_to_earnings"):
        assert out[f].null_count() == 3
    assert out["price_to_book_status"].to_list() == ["no_shares", "shares_stale", "no_close_raw"]
    assert out["dividend_yield"].to_list() == [
        0.05,
        0.05,
        0.05,
    ]  # no necesita acciones ni close_raw
    assert out["market_cap"].null_count() == 3


def test_report_states_propagate() -> None:
    out = run(
        [
            row("a", has_report=False),
            row("b", is_stale=True),
            row("c", revenue_ttm=None, revenue_ttm_status="not_applicable"),
            row("d", net_income_ttm=None, net_income_ttm_status="not_reported"),
        ]
    ).sort("company_id")
    assert out["price_to_book_status"].to_list() == ["no_report", "stale", "ok", "ok"]
    assert out["price_to_sales_status"].to_list()[2] == "not_applicable"
    assert out["price_to_earnings_status"].to_list()[3] == "not_reported"
    # log_market_cap no depende de informes
    assert out["log_market_cap_status"].to_list() == ["ok"] * 4


def test_dividend_yield_states() -> None:
    out = run(
        [
            row("a", dividends_ttm=None),
            row("b", close_split_adjusted=0.0),
            row("c", dividends_ttm=0.0),
        ]
    ).sort("company_id")
    assert out["dividend_yield_status"].to_list() == ["no_dividend_data", "no_price", "ok"]
    assert out["dividend_yield"].to_list() == [None, None, 0.0]


def test_status_values_are_in_closed_vocabulary() -> None:
    out = run(
        [
            row("a", has_report=False),
            row("b", close_raw=None),
            row("c", shares_asof=None, shares_status="no_shares"),
        ]
    )
    for c in fv.STATUS_COLUMNS:
        assert set(out[c].to_list()) <= set(fv.STATUSES)


def test_missing_columns_fail() -> None:
    df = pl.DataFrame([row()]).drop("dividends_ttm")
    try:
        fv.valuation_features(df, set())
    except ValueError as e:
        assert "dividends_ttm" in str(e)
    else:  # pragma: no cover
        raise AssertionError("debía fallar")


def test_feature_list_matches_signed_config() -> None:
    from stockpredictor.transform import valuation as tv

    cfg = tv.load_config()
    assert tuple(cfg["features"]) == fv.FEATURE_NAMES
    not_applicable = tuple(k for k, v in cfg["features"].items() if not v["financial"])
    assert not_applicable == fv.FINANCIAL_NOT_APPLICABLE
