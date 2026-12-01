"""Contratos pandera.polars de las tablas del paquete de entrada (ADR 0062, nivel L1).

Independientes de proveedor: ``source`` es texto libre declarado en el manifiesto. Un fallo de nivel
``error`` bloquea; uno de nivel ``warning`` va al informe. Las columnas salen de
``quality/input_spec.py`` (única fuente de verdad); aquí solo se añaden dominios y reglas por fila.
Los contratos de ``quality/schemas.py`` (interim actual) no se tocan.
"""

from __future__ import annotations

import datetime as dt

import pandera.polars as pa
import polars as pl

from stockpredictor.quality import input_spec as sp
from stockpredictor.quality.schemas import (
    ADJ_ABOVE_CLOSE_TOL,
    FUNDAMENTAL_CONCEPTS,
    FUNDAMENTAL_PERIOD_TYPES,
    FUNDAMENTAL_SCOPES,
    PRICE_QUALITY,
    VALUE_STATUSES,
    _failures,
    _row_check,
)

CONFIDENCE = ("high", "medium", "low")
EVENT_KINDS_INPUT = ("split", "dividend")
RETURN_TYPES = ("price", "total")
VERIFICATION_KINDS = ("close_raw", "available_at", "shares", "market_cap")
VALUE_KINDS = ("close_raw", "shares", "market_cap")
CLOSE_ORIGINS = ("observed", "reconstructed")
SHARES_SOURCES = (
    "capital_over_nominal",
    "filing_cover",
    "company_ir",
    "corporate_action",
    "third_party",
)
CURRENCY_RE = r"^[A-Z]{3}$"
ISIN_RE = r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$"
PAIR_RE = r"^[A-Z]{6}$"
# Columnas de fecha que no pueden ser posteriores a ``as_of`` (nada del futuro en el paquete).
AS_OF_COLUMNS: dict[str, tuple[str, ...]] = {
    "index_membership": ("valid_from",),
    "prices_daily": ("date",),
    "price_adjustment_events": ("date",),
    "fundamentals_reported": ("available_at",),
    "shares_outstanding": ("available_at", "as_of_date"),
    "index_level": ("date",),
    "fx": ("date",),
}

# Duración habitual (días entre period_start y period_end) por tipo de periodo; fuera de ella
# hay ejercicios irregulares reales, así que solo avisa. Se miden con la ``period_start`` aportada.
PERIOD_DAYS: dict[str, tuple[int, int]] = {"half_year": (170, 195), "year": (355, 375)}

_nn = pl.col


def _column_checks() -> dict[str, dict[str, list[pa.Check]]]:
    pos = pa.Check.gt(0)
    return {
        "index_membership": {"confidence": [pa.Check.isin(CONFIDENCE)]},
        "companies": {
            "currency": [pa.Check.str_matches(CURRENCY_RE)],
            "delisting_reason": [],
        },
        "prices_daily": {
            "adj_close": [pos],
            "close_split_adjusted": [pos],
            "close_raw": [pos],
            "close_raw_origin": [pa.Check.isin(CLOSE_ORIGINS)],
            "open": [pos],
            "high": [pos],
            "low": [pos],
            "volume": [pa.Check.ge(0)],
            "price_quality": [pa.Check.isin(PRICE_QUALITY)],
        },
        "price_adjustment_events": {"event_kind": [pa.Check.isin(EVENT_KINDS_INPUT)]},
        "fundamentals_reported": {
            "scope": [pa.Check.isin(FUNDAMENTAL_SCOPES)],
            "period_type": [pa.Check.isin(FUNDAMENTAL_PERIOD_TYPES)],
            "concept": [pa.Check.isin(FUNDAMENTAL_CONCEPTS)],
            "version": [pa.Check.ge(0)],
            "value_status": [pa.Check.isin(VALUE_STATUSES)],
            "currency": [pa.Check.str_matches(CURRENCY_RE)],
        },
        "shares_outstanding": {
            "shares": [pos],
            "nominal_value": [pos],
            "capital_value": [pos],
            "shares_source": [pa.Check.isin(SHARES_SOURCES)],
        },
        "index_level": {"level": [pos], "return_type": [pa.Check.isin(RETURN_TYPES)]},
        "fx": {"pair": [pa.Check.str_matches(PAIR_RE)], "rate": [pos]},
        "calendar": {},
        "verification_points": {
            "kind": [pa.Check.isin(VERIFICATION_KINDS)],
            "value": [pa.Check.gt(0)],
        },
    }


def _row_checks() -> dict[str, list[pa.Check]]:
    return {
        "prices_daily": [
            _row_check(
                _nn("adj_close").is_not_null()
                | _nn("close_split_adjusted").is_not_null()
                | _nn("close_raw").is_not_null(),
                "row_has_a_close",
            ),
            _row_check(
                pl.when(_nn("adj_close").is_not_null())
                .then(_nn("close_split_adjusted").is_not_null())
                .otherwise(True),
                "adj_close_requires_close_split_adjusted",
            ),
            _row_check(
                _nn("adj_close") <= _nn("close_split_adjusted") * (1 + ADJ_ABOVE_CLOSE_TOL),
                "adj_close_not_above_close",
            ),
            _row_check(
                pl.when(_nn("close_raw_origin").is_not_null())
                .then(_nn("close_raw").is_not_null())
                .otherwise(True),
                "close_raw_origin_requires_close_raw",
            ),
            _row_check(
                pl.when(_nn("price_quality") == "raw_verified")
                .then(_nn("close_raw").is_not_null())
                .otherwise(True),
                "raw_verified_has_close_raw",
            ),
        ],
        "price_adjustment_events": [
            _row_check(
                pl.when(_nn("event_kind") == "split")
                .then(_nn("ratio").is_not_null() & (_nn("ratio") > 0))
                .otherwise(True),
                "split_has_ratio",
            ),
            _row_check(
                pl.when(_nn("event_kind") == "dividend")
                .then(_nn("amount").is_not_null() & (_nn("amount") >= 0))
                .otherwise(True),
                "dividend_has_amount",
            ),
        ],
        "fundamentals_reported": [
            _row_check(
                pl.when(_nn("value_status") == "ok")
                .then(_nn("value").is_not_null() & _nn("value").is_finite())
                .otherwise(_nn("value").is_null()),
                "value_matches_value_status",
            ),
            # Regla 1 (innegociable): una cifra no puede conocerse antes de que acabe su periodo.
            _row_check(
                _nn("available_at") >= _nn("period_end"), "available_at_not_before_period_end"
            ),
            _row_check(
                pl.when(_nn("period_start").is_not_null())
                .then(_nn("period_start") < _nn("period_end"))
                .otherwise(True),
                "period_start_before_period_end",
            ),
            _row_check(
                pl.when(_nn("version") > 0)
                .then(_nn("is_restated").fill_null(True))
                .otherwise(True),
                "later_version_is_restated",
            ),
        ],
        "verification_points": [
            _row_check(
                pl.when(_nn("kind").is_in(list(VALUE_KINDS)))
                .then(_nn("value").is_not_null())
                .otherwise(True),
                "value_point_has_value",
            ),
            _row_check(
                pl.when(_nn("kind").is_in(["shares", "market_cap"]))
                .then(_nn("source_ref").is_not_null())
                .otherwise(True),
                "shares_or_market_cap_point_has_source_ref",
            ),
            _row_check(
                pl.when(_nn("kind") == "available_at")
                .then(_nn("date_value").is_not_null())
                .otherwise(True),
                "available_at_point_has_date_value",
            ),
        ],
        "shares_outstanding": [
            _row_check(
                pl.when(_nn("as_of_date").is_not_null())
                .then(_nn("as_of_date") <= _nn("available_at"))
                .otherwise(True),
                "as_of_date_not_after_available_at",
            ),
            _row_check(
                pl.when(_nn("shares_source") == "capital_over_nominal")
                .then(_nn("nominal_value").is_not_null() & _nn("capital_value").is_not_null())
                .otherwise(True),
                "capital_over_nominal_has_inputs",
            ),
        ],
        "index_membership": [
            _row_check(
                pl.when(_nn("valid_to").is_not_null())
                .then(_nn("valid_to") >= _nn("valid_from"))
                .otherwise(True),
                "valid_to_not_before_valid_from",
            ),
        ],
        "companies": [
            _row_check(
                pl.when(_nn("delisting_date").is_not_null() & _nn("listing_date").is_not_null())
                .then(_nn("delisting_date") >= _nn("listing_date"))
                .otherwise(True),
                "delisting_not_before_listing",
            ),
        ],
    }


def error_schema(table: str, as_of: dt.date) -> pa.DataFrameSchema:
    spec = sp.TABLES[table]
    col_checks = _column_checks()[table]
    cols: dict[str, pa.Column] = {}
    for c in spec.columns:
        checks = list(col_checks.get(c.name, []))
        if c.name in AS_OF_COLUMNS.get(table, ()):
            checks.append(pa.Check.le(as_of))
        cols[c.name] = pa.Column(c.dtype, checks or None, nullable=c.nullable)
    return pa.DataFrameSchema(
        cols, checks=_row_checks().get(table, []), strict=True, ordered=False, name=table
    )


def warning_schema(table: str) -> pa.DataFrameSchema | None:
    """Reglas que avisan sin bloquear (precios fuera de su rango del día, ISIN mal formado)."""
    if table == "prices_daily":
        spec = sp.TABLES[table]
        cols = {c.name: pa.Column(c.dtype, nullable=True) for c in spec.columns}
        checks = [
            _row_check(_nn("high") >= _nn("low"), "high_not_below_low"),
            _row_check(
                (_nn("adj_close") / _nn("close_split_adjusted")) >= 0.1, "adj_ratio_not_tiny"
            ),
            _row_check(_nn("date").dt.weekday() <= 5, "date_is_weekday"),
        ]
        return pa.DataFrameSchema(cols, checks=checks, strict=False, name=f"{table}_warnings")
    if table == "fundamentals_reported":
        spec = sp.TABLES[table]
        cols = {c.name: pa.Column(c.dtype, nullable=True) for c in spec.columns}
        days = (_nn("period_end") - _nn("period_start")).dt.total_days()
        usual = (
            pl.when(_nn("period_type") == "half_year")
            .then(days.is_between(*PERIOD_DAYS["half_year"]))
            .when(_nn("period_type") == "year")
            .then(days.is_between(*PERIOD_DAYS["year"]))
            .otherwise(True)
        )
        checks = [
            _row_check(
                pl.when(_nn("period_start_derived")).then(True).otherwise(usual),
                "period_duration_usual",
            )
        ]
        return pa.DataFrameSchema(cols, checks=checks, strict=False, name=f"{table}_warnings")
    if table == "companies":
        cols = {"isin": pa.Column(pl.String, pa.Check.str_matches(ISIN_RE), nullable=True)}
        return pa.DataFrameSchema(cols, strict=False, name="companies_warnings")
    return None


def contract_failures(
    table: str, df: pl.DataFrame, as_of: dt.date
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(errores, avisos) del contrato de una tabla; vacíos si cumple."""
    errors = _failures(error_schema(table, as_of), df)
    ws = warning_schema(table)
    warns = _failures(ws, df) if ws is not None else errors.clear()
    return errors, warns
