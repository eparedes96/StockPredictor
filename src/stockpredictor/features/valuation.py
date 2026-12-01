"""Features de valoración (ADR 0065): market cap, P/B, P/S, P/E y dividend yield.

Entrada: una tabla ya alineada y unida por la clave exacta ``(company_id, date)`` en el dataset
(fundamentales de ``transform.fundamentals.align_fundamentals``, acciones de
``transform.valuation.align_shares``, ``close_raw`` y ``close_split_adjusted`` de la sesión
``date`` y ``dividends_ttm``). Este módulo **no une tablas por fecha** (CLAUDE.md §4): solo calcula
razones fila a fila. Solo polars.

Lista cerrada (``configs/valuation.yaml``):

* ``market_cap = close_raw_t × acciones_vigentes_t`` (regla 4); ``log_market_cap = ln(market_cap)``.
* ``price_to_book = market_cap / patrimonio_t0``; ``price_to_sales = market_cap / ingresos_ttm``;
  ``price_to_earnings = market_cap / resultado_neto_ttm``.
* ``dividend_yield = dividendos_ttm / close_split_adjusted_t``: el factor de splits se cancela
  (misma base en cierre e importes), así que no necesita acciones.

Nulos: cada feature lleva ``<feature>_status`` (``ok``, ``no_report``, ``stale``,
``not_applicable``, ``insufficient_history``, ``extraction_error``, ``not_reported``,
``denominator_non_positive``, ``no_close_raw``, ``no_price``, ``no_shares``, ``shares_stale`` o
``no_dividend_data``). Un denominador ≤ 0 da ``NaN`` (nulo) más ese estado, nunca ``inf``: el
estado es el indicador. Entidades financieras (bancos y aseguradoras): ``price_to_sales`` es
``not_applicable`` (sus ingresos no son comparables, ADR 0025).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import polars as pl

from stockpredictor.features.fundamentals import (
    ST_DENOMINATOR,
    ST_NO_REPORT,
    ST_NOT_APPLICABLE,
    ST_OK,
    ST_STALE,
)

FEATURE_NAMES = (
    "log_market_cap",
    "price_to_book",
    "price_to_sales",
    "price_to_earnings",
    "dividend_yield",
)
FINANCIAL_NOT_APPLICABLE = ("price_to_sales",)
ST_NO_CLOSE_RAW = "no_close_raw"
ST_NO_PRICE = "no_price"
ST_NO_SHARES = "no_shares"
ST_SHARES_STALE = "shares_stale"
ST_NO_DIVIDEND_DATA = "no_dividend_data"
STATUSES = (
    ST_OK,
    ST_NO_REPORT,
    ST_STALE,
    ST_NOT_APPLICABLE,
    "insufficient_history",
    "extraction_error",
    "not_reported",
    ST_DENOMINATOR,
    ST_NO_CLOSE_RAW,
    ST_NO_PRICE,
    ST_NO_SHARES,
    ST_SHARES_STALE,
    ST_NO_DIVIDEND_DATA,
)
STATUS_COLUMNS = tuple(f"{f}_status" for f in FEATURE_NAMES)
OUTPUT_COLUMNS = (
    "company_id",
    "date",
    "is_financial",
    "market_cap",
    *FEATURE_NAMES,
    *STATUS_COLUMNS,
)
REQUIRED_INPUT = (
    "company_id",
    "date",
    "has_report",
    "is_stale",
    "net_income_ttm",
    "revenue_ttm",
    "equity_t0",
    "net_income_ttm_status",
    "revenue_ttm_status",
    "equity_t0_status",
    "shares_asof",
    "shares_status",
    "close_raw",
    "close_split_adjusted",
    "dividends_ttm",
)
_PRIORITY = ("not_applicable", "insufficient_history", "extraction_error", "not_reported")


def _inputs_status(cols: Iterable[str]) -> pl.Expr:
    cols = list(cols)
    expr: Any = pl.when(pl.lit(False)).then(pl.lit(ST_OK))
    for s in _PRIORITY:
        expr = expr.when(pl.any_horizontal(*[pl.col(c) == s for c in cols])).then(pl.lit(s))
    out: pl.Expr = expr.otherwise(pl.lit(ST_OK))
    return out


def valuation_features(joined: pl.DataFrame, financial: set[str]) -> pl.DataFrame:
    """Las cinco features y sus estados, una fila por ``(company_id, date)`` de ``joined``."""
    missing = [c for c in REQUIRED_INPUT if c not in joined.columns]
    if missing:
        raise ValueError(f"faltan columnas de valoración: {missing}")
    mcap = pl.when(
        (pl.col("close_raw") > 0) & (pl.col("shares_asof") > 0) & (pl.col("shares_status") == ST_OK)
    ).then(pl.col("close_raw") * pl.col("shares_asof"))
    df = joined.with_columns(
        pl.col("company_id").is_in(sorted(financial)).alias("is_financial"),
        mcap.alias("market_cap"),
    )
    # --- estado y valor de las que dependen de la capitalización -------------------------------
    mc_state = (
        pl.when(pl.col("close_raw").is_null() | ~(pl.col("close_raw") > 0))
        .then(pl.lit(ST_NO_CLOSE_RAW))
        .when(pl.col("shares_status") != ST_OK)
        .then(pl.col("shares_status"))
        .otherwise(pl.lit(ST_OK))
    )
    spec: dict[str, tuple[pl.Expr, list[str]]] = {
        "price_to_book": (pl.col("equity_t0"), ["equity_t0_status"]),
        "price_to_sales": (pl.col("revenue_ttm"), ["revenue_ttm_status"]),
        "price_to_earnings": (pl.col("net_income_ttm"), ["net_income_ttm_status"]),
    }
    values: list[pl.Expr] = []
    status: list[pl.Expr] = []
    # log_market_cap: no depende de informes
    status.append(
        pl.when(mc_state != ST_OK)
        .then(mc_state)
        .otherwise(pl.lit(ST_OK))
        .alias("log_market_cap_status")
    )
    values.append(
        pl.when(pl.col("market_cap") > 0).then(pl.col("market_cap").log()).alias("log_market_cap")
    )
    for name, (den, st_cols) in spec.items():
        fin_na = pl.col("is_financial") & pl.lit(name in FINANCIAL_NOT_APPLICABLE)
        in_status = _inputs_status(st_cols)
        ok_inputs = in_status == ST_OK
        status.append(
            pl.when(fin_na)
            .then(pl.lit(ST_NOT_APPLICABLE))
            .when(mc_state != ST_OK)
            .then(mc_state)
            .when(~pl.col("has_report"))
            .then(pl.lit(ST_NO_REPORT))
            .when(pl.col("is_stale"))
            .then(pl.lit(ST_STALE))
            .when(~ok_inputs)
            .then(in_status)
            .when(den.is_null())
            .then(pl.lit("not_reported"))
            .when(~(den > 0))
            .then(pl.lit(ST_DENOMINATOR))
            .otherwise(pl.lit(ST_OK))
            .alias(f"{name}_status")
        )
        values.append(
            pl.when(
                ~fin_na
                & (mc_state == ST_OK)
                & pl.col("has_report")
                & ~pl.col("is_stale")
                & ok_inputs
                & (den > 0)
            )
            .then(pl.col("market_cap") / den)
            .otherwise(None)
            .alias(name)
        )
    # dividend_yield: cierre ajustado por splits y dividendos en la misma base; sin acciones
    price_ok = pl.col("close_split_adjusted") > 0
    status.append(
        pl.when(~price_ok.fill_null(False))
        .then(pl.lit(ST_NO_PRICE))
        .when(pl.col("dividends_ttm").is_null())
        .then(pl.lit(ST_NO_DIVIDEND_DATA))
        .otherwise(pl.lit(ST_OK))
        .alias("dividend_yield_status")
    )
    values.append(
        pl.when(price_ok & pl.col("dividends_ttm").is_not_null())
        .then(pl.col("dividends_ttm") / pl.col("close_split_adjusted"))
        .otherwise(None)
        .alias("dividend_yield")
    )
    out = df.with_columns(*values).with_columns(*status)
    return out.select(OUTPUT_COLUMNS).sort("company_id", "date")
