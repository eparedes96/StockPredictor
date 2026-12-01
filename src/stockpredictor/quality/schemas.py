"""Contratos de datos (pandera.polars) de las tablas de precios del interim (CV-1, ADR 0039).

Cada tabla tiene dos esquemas: ``error`` (una violación rechaza la tabla) y ``warning`` (se
devuelve en el resultado y va al informe de calidad, pero no bloquea). Los mismos contratos
validan los datos subidos por el usuario. ``SCHEMA_VERSION`` viaja en el manifiesto de cada
escritura; subirlo es un cambio de contrato y exige un ADR.

Solo polars: pandera.polars no usa pandas.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaErrors

SCHEMA_VERSION = "1"

PRICE_QUALITY = ("raw_verified", "split_only", "adj_only", "close_only")
PRICE_SOURCES = ("yahoo", "bolsamania", "package")  # "package": paquete de entrada (ADR 0063)
RAW_CLOSE_SOURCES = ("bolsamania", "package")  # fuentes que pueden traer ``close_raw``
EVENT_KINDS = ("split", "dividend", "adj_ratio_step", "close_jump")
EVENT_SOURCES = ("yahoo_event", "derived_ratio", "derived_close", "package_event")
EVENT_CLASSIFICATIONS = ("declared", "dividend", "undeclared", "unclassified")

# Tolerancia numérica: adj_close no puede superar al cierre (los dividendos solo lo bajan).
ADJ_ABOVE_CLOSE_TOL = 1e-6
WARN_ABS_LOG_RETURN = 0.5  # |ln(P_t / P_{t-1})| a partir de la cual se avisa
WARN_ADJ_RATIO_MIN = 0.1  # adj_close / close por debajo de esto es sospechoso


class DataContractError(ValueError):
    """La tabla incumple su contrato. ``failures`` lista los casos (columna, check, valor)."""

    def __init__(self, table: str, failures: pl.DataFrame):
        self.table = table
        self.failures = failures
        checks = failures.get_column("check").unique().sort().to_list() if failures.height else []
        super().__init__(f"{table}: {failures.height} fallos de contrato ({', '.join(checks)})")


@dataclass(frozen=True)
class ContractResult:
    table: str
    schema_version: str
    n_rows: int
    warnings: pl.DataFrame  # columnas: check, column, n_cases


def _row_check(expr: pl.Expr, name: str) -> pa.Check:
    """Check por fila a partir de una expresión booleana (nulos cuentan como cumplido)."""
    return pa.Check(
        lambda data: data.lazyframe.select(expr.fill_null(True)),
        name=name,
        element_wise=False,
    )


def _prices_error_schema(as_of: dt.date) -> pa.DataFrameSchema:
    pos = pa.Check.gt(0)
    cols = {
        "company_id": pa.Column(pl.String, nullable=False),
        "date": pa.Column(pl.Date, pa.Check.le(as_of), nullable=False),
        "close_split_adjusted": pa.Column(pl.Float64, pos, nullable=True),
        "close_raw": pa.Column(pl.Float64, pos, nullable=True),
        "adj_close": pa.Column(pl.Float64, pos, nullable=True),
        "open": pa.Column(pl.Float64, pos, nullable=True),
        "high": pa.Column(pl.Float64, pos, nullable=True),
        "low": pa.Column(pl.Float64, pos, nullable=True),
        "volume": pa.Column(pl.Int64, pa.Check.ge(0), nullable=True),
        "price_quality": pa.Column(pl.String, pa.Check.isin(PRICE_QUALITY), nullable=False),
        "source": pa.Column(pl.String, pa.Check.isin(PRICE_SOURCES), nullable=False),
        "snapshot_id": pa.Column(pl.String, nullable=False),
        "is_test_data": pa.Column(pl.Boolean, nullable=False),
    }
    nn = pl.col
    checks = [
        _row_check(
            nn("close_split_adjusted").is_not_null() | nn("close_raw").is_not_null(),
            "row_has_a_close",
        ),
        # adj_close sin cierre del que derivarse: se rechaza.
        _row_check(
            pl.when(nn("adj_close").is_not_null())
            .then(nn("close_split_adjusted").is_not_null())
            .otherwise(True),
            "adj_close_requires_close_split_adjusted",
        ),
        _row_check(
            nn("adj_close") <= nn("close_split_adjusted") * (1 + ADJ_ABOVE_CLOSE_TOL),
            "adj_close_not_above_close",
        ),
        # Coherencia entre price_quality y las columnas presentes.
        _row_check(
            pl.when(nn("price_quality") == "adj_only")
            .then(nn("adj_close").is_not_null() & nn("close_split_adjusted").is_not_null())
            .when(nn("price_quality") == "split_only")
            .then(nn("adj_close").is_null() & nn("close_split_adjusted").is_not_null())
            .when(nn("price_quality") == "close_only")
            .then(
                nn("adj_close").is_null()
                & nn("close_split_adjusted").is_null()
                & nn("close_raw").is_not_null()
            )
            .when(nn("price_quality") == "raw_verified")
            .then(nn("close_raw").is_not_null())
            .otherwise(True),
            "price_quality_matches_columns",
        ),
        # Un cierre real solo puede venir de una fuente que lo da.
        _row_check(
            pl.when(nn("close_raw").is_not_null())
            .then(nn("source").is_in(list(RAW_CLOSE_SOURCES)))
            .otherwise(True),
            "close_raw_only_from_raw_source",
        ),
    ]
    return pa.DataFrameSchema(
        cols,
        checks=checks,
        unique=["company_id", "date"],
        strict=True,
        ordered=False,
        name="prices_daily",
    )


def _prices_warning_schema() -> pa.DataFrameSchema:
    nn = pl.col
    cols: dict[str, pa.Column] = {}
    checks = [
        _row_check(nn("high") >= nn("low"), "high_not_below_low"),
        _row_check(
            (nn("adj_close") / nn("close_split_adjusted")) >= WARN_ADJ_RATIO_MIN,
            "adj_close_ratio_not_extreme",
        ),
    ]
    return pa.DataFrameSchema(cols, checks=checks, strict=False, name="prices_daily_warnings")


_EVENT_COLUMNS = {
    "company_id": pa.Column(pl.String, nullable=False),
    "date": pa.Column(pl.Date, nullable=False),
    "event_kind": pa.Column(pl.String, pa.Check.isin(EVENT_KINDS), nullable=False),
    "event_source": pa.Column(pl.String, pa.Check.isin(EVENT_SOURCES), nullable=False),
    "classification": pa.Column(pl.String, pa.Check.isin(EVENT_CLASSIFICATIONS), nullable=False),
    "ln_step": pa.Column(pl.Float64, nullable=True),
    "amount": pa.Column(pl.Float64, nullable=True),
    "split_ratio": pa.Column(pl.String, nullable=True),
    "confirmed": pa.Column(pl.Boolean, nullable=False),
    "snapshot_id": pa.Column(pl.String, nullable=False),
}


def _events_error_schema(as_of: dt.date) -> pa.DataFrameSchema:
    cols = dict(_EVENT_COLUMNS)
    cols["date"] = pa.Column(pl.Date, pa.Check.le(as_of), nullable=False)
    nn = pl.col
    checks = [
        _row_check(
            pl.when(nn("event_kind").is_in(["adj_ratio_step", "close_jump"]))
            .then(nn("ln_step").is_not_null())
            .otherwise(True),
            "derived_event_has_ln_step",
        ),
        _row_check(
            pl.when(nn("event_kind") == "split")
            .then(nn("classification") == "declared")
            .otherwise(True),
            "split_is_declared",
        ),
        _row_check(
            pl.when(nn("event_kind") == "dividend")
            .then(nn("amount").is_not_null() & (nn("amount") >= 0))
            .otherwise(True),
            "dividend_has_amount",
        ),
    ]
    return pa.DataFrameSchema(
        cols,
        checks=checks,
        unique=["company_id", "date", "event_kind", "event_source"],
        strict=True,
        ordered=False,
        name="price_adjustment_events",
    )


def _empty_warnings() -> pl.DataFrame:
    return pl.DataFrame(schema={"check": pl.String, "column": pl.String, "n_cases": pl.Int64})


def _failures(schema: pa.DataFrameSchema, df: pl.DataFrame) -> pl.DataFrame:
    """Casos que incumplen ``schema`` (vacío si lo cumple), uno por (check, columna)."""
    try:
        schema.validate(df, lazy=True)
    except SchemaErrors as exc:
        return exc.failure_cases
    return pl.DataFrame(
        schema={
            "failure_case": pl.String,
            "schema_context": pl.String,
            "column": pl.String,
            "check": pl.String,
        }
    )


def validate_prices_daily(df: pl.DataFrame, as_of: dt.date) -> ContractResult:
    """Valida ``prices_daily``; lanza ``DataContractError`` ante un fallo de nivel error."""
    failures = _failures(_prices_error_schema(as_of), df)
    if failures.height:
        raise DataContractError("prices_daily", failures)
    warn = _failures(_prices_warning_schema(), df)
    return ContractResult("prices_daily", SCHEMA_VERSION, df.height, _summarize(warn))


def validate_price_adjustment_events(df: pl.DataFrame, as_of: dt.date) -> ContractResult:
    failures = _failures(_events_error_schema(as_of), df)
    if failures.height:
        raise DataContractError("price_adjustment_events", failures)
    return ContractResult("price_adjustment_events", SCHEMA_VERSION, df.height, _empty_warnings())


def _summarize(failures: pl.DataFrame) -> pl.DataFrame:
    if not failures.height:
        return _empty_warnings()
    return (
        failures.group_by("check", "column")
        .agg(pl.len().cast(pl.Int64).alias("n_cases"))
        .with_columns(pl.col("column").fill_null(""))
        .sort("check", "column")
    )


PRICES_DAILY_COLUMNS: dict[str, pl.DataType | type[pl.DataType]] = {
    "company_id": pl.String,
    "date": pl.Date,
    "close_split_adjusted": pl.Float64,
    "close_raw": pl.Float64,
    "adj_close": pl.Float64,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "volume": pl.Int64,
    "price_quality": pl.String,
    "source": pl.String,
    "snapshot_id": pl.String,
    "is_test_data": pl.Boolean,
}

EVENT_COLUMNS: dict[str, pl.DataType | type[pl.DataType]] = {
    "company_id": pl.String,
    "date": pl.Date,
    "event_kind": pl.String,
    "event_source": pl.String,
    "classification": pl.String,
    "ln_step": pl.Float64,
    "amount": pl.Float64,
    "split_ratio": pl.String,
    "confirmed": pl.Boolean,
    "snapshot_id": pl.String,
}


# --- Fundamentales (FS-2, ADR 0055) ---------------------------------------------------------------
# Versión propia: el contrato de precios no cambia, así que ``SCHEMA_VERSION`` no sube (ADR 0039).
FUNDAMENTALS_SCHEMA_VERSION = "1"

FUNDAMENTAL_CONCEPTS = (
    "revenue",
    "net_income",
    "pre_tax_income",
    "income_tax_expense",
    "depreciation_amortization",
    "operating_cash_flow",
    "cash",
    "total_assets",
    "equity",
    "total_liabilities_equity",
    "financial_debt",
)
FUNDAMENTAL_SCOPES = ("consolidated", "individual")
FUNDAMENTAL_PERIOD_TYPES = ("half_year", "year")
# Nulos (CLAUDE.md, sección 4): distinguir los tres motivos, nunca un NaN mudo.
VALUE_STATUSES = ("ok", "not_applicable", "not_reported", "extraction_error")
AVAILABLE_AT_SOURCES = ("cnmv_detail", "package", "estimated_conservative", "invented_test")
FILING_PARSE_STATUSES = ("ok", "no_xbrl", "extraction_error")
IDENTITY_WARN_REL_TOL = 0.005  # activo frente a pasivo + patrimonio: aviso por encima del 0,5 %

FUNDAMENTALS_COLUMNS: dict[str, pl.DataType | type[pl.DataType]] = {
    "company_id": pl.String,
    "issuer_code": pl.String,
    "scope": pl.String,
    "period_start": pl.Date,
    "period_end": pl.Date,
    "period_type": pl.String,
    "fiscal_year": pl.Int64,
    "concept": pl.String,
    "version": pl.Int64,
    "value": pl.Float64,
    "value_status": pl.String,
    "currency": pl.String,
    "available_at": pl.Date,
    "available_at_estimated": pl.Boolean,
    "available_at_source": pl.String,
    "source_filing_id": pl.String,
    "taxonomy": pl.String,
    "is_restated": pl.Boolean,
    "first_release_value": pl.Float64,
    "is_test_data": pl.Boolean,
}

FILINGS_COLUMNS: dict[str, pl.DataType | type[pl.DataType]] = {
    "source_filing_id": pl.String,
    "company_id": pl.String,
    "issuer_code": pl.String,
    "issuer_type": pl.String,
    "period_start": pl.Date,
    "period_end": pl.Date,
    "period_type": pl.String,
    "fiscal_year": pl.Int64,
    "published_at": pl.Date,
    "available_at": pl.Date,
    "available_at_estimated": pl.Boolean,
    "available_at_source": pl.String,
    "taxonomy": pl.String,
    "parse_status": pl.String,
    "parse_error": pl.String,
    "scopes": pl.String,
    "superseded_by": pl.String,
    "is_test_data": pl.Boolean,
}


def _fundamentals_error_schema(as_of: dt.date) -> pa.DataFrameSchema:
    nn = pl.col
    cols = {
        "company_id": pa.Column(pl.String, nullable=False),
        "issuer_code": pa.Column(pl.String, nullable=False),
        "scope": pa.Column(pl.String, pa.Check.isin(FUNDAMENTAL_SCOPES), nullable=False),
        "period_start": pa.Column(pl.Date, nullable=False),
        "period_end": pa.Column(pl.Date, nullable=False),
        "period_type": pa.Column(
            pl.String, pa.Check.isin(FUNDAMENTAL_PERIOD_TYPES), nullable=False
        ),
        "fiscal_year": pa.Column(pl.Int64, nullable=False),
        "concept": pa.Column(pl.String, pa.Check.isin(FUNDAMENTAL_CONCEPTS), nullable=False),
        "version": pa.Column(pl.Int64, pa.Check.ge(0), nullable=False),
        "value": pa.Column(pl.Float64, nullable=True),
        "value_status": pa.Column(pl.String, pa.Check.isin(VALUE_STATUSES), nullable=False),
        "currency": pa.Column(pl.String, nullable=False),
        # Regla 9: un dato real sin fecha de disponibilidad se rechaza (nullable=False).
        "available_at": pa.Column(pl.Date, pa.Check.le(as_of), nullable=False),
        "available_at_estimated": pa.Column(pl.Boolean, nullable=False),
        "available_at_source": pa.Column(
            pl.String, pa.Check.isin(AVAILABLE_AT_SOURCES), nullable=False
        ),
        "source_filing_id": pa.Column(pl.String, nullable=False),
        "taxonomy": pa.Column(pl.String, nullable=False),
        "is_restated": pa.Column(pl.Boolean, nullable=False),
        "first_release_value": pa.Column(pl.Float64, nullable=True),
        "is_test_data": pa.Column(pl.Boolean, nullable=False),
    }
    checks = [
        _row_check(nn("period_start") < nn("period_end"), "period_start_before_end"),
        # La fecha de disponibilidad no puede preceder al cierre del periodo.
        _row_check(nn("available_at") >= nn("period_end"), "available_not_before_period_end"),
        _row_check(
            (nn("value_status") == "ok") == nn("value").is_not_null(),
            "value_present_iff_status_ok",
        ),
        _row_check(nn("value").is_finite(), "value_is_finite"),
        _row_check(
            pl.when(nn("version") > 0).then(nn("value_status") == "ok").otherwise(True),
            "restatement_rows_have_value",
        ),
        _row_check(nn("is_restated") == (nn("version") > 0), "is_restated_matches_version"),
        _row_check(
            nn("available_at_estimated") == (nn("available_at_source") == "estimated_conservative"),
            "estimated_flag_matches_source",
        ),
        # Un dato real nunca lleva fecha inventada; la inventada exige is_test_data (ADR 0017).
        _row_check(
            (nn("available_at_source") == "invented_test") == nn("is_test_data"),
            "invented_date_only_in_test_data",
        ),
    ]
    return pa.DataFrameSchema(
        cols,
        checks=checks,
        unique=["company_id", "scope", "period_end", "period_type", "concept", "version"],
        strict=True,
        ordered=False,
        name="fundamentals_reported",
    )


def _fundamentals_warning_schema() -> pa.DataFrameSchema:
    nn = pl.col
    checks = [
        # Lo normal es que el efectivo, el activo y el patrimonio total no sean negativos.
        _row_check(
            pl.when(nn("concept").is_in(["total_assets", "cash"]) & (nn("value_status") == "ok"))
            .then(nn("value") >= 0)
            .otherwise(True),
            "assets_and_cash_non_negative",
        ),
        _row_check(
            pl.when(nn("concept") == "depreciation_amortization")
            .then(nn("value") >= 0)
            .otherwise(True),
            "depreciation_non_negative",
        ),
    ]
    return pa.DataFrameSchema({}, checks=checks, strict=False, name="fundamentals_warnings")


def _filings_error_schema(as_of: dt.date) -> pa.DataFrameSchema:
    nn = pl.col
    cols = {
        "source_filing_id": pa.Column(pl.String, nullable=False),
        "company_id": pa.Column(pl.String, nullable=False),
        "issuer_code": pa.Column(pl.String, nullable=False),
        "issuer_type": pa.Column(pl.String, nullable=False),
        "period_start": pa.Column(pl.Date, nullable=False),
        "period_end": pa.Column(pl.Date, nullable=False),
        "period_type": pa.Column(
            pl.String, pa.Check.isin(FUNDAMENTAL_PERIOD_TYPES), nullable=False
        ),
        "fiscal_year": pa.Column(pl.Int64, nullable=False),
        "published_at": pa.Column(pl.Date, nullable=True),
        "available_at": pa.Column(pl.Date, pa.Check.le(as_of), nullable=False),
        "available_at_estimated": pa.Column(pl.Boolean, nullable=False),
        "available_at_source": pa.Column(
            pl.String, pa.Check.isin(AVAILABLE_AT_SOURCES), nullable=False
        ),
        "taxonomy": pa.Column(pl.String, nullable=False),
        "parse_status": pa.Column(pl.String, pa.Check.isin(FILING_PARSE_STATUSES), nullable=False),
        "parse_error": pa.Column(pl.String, nullable=False),
        "scopes": pa.Column(pl.String, nullable=False),
        "superseded_by": pa.Column(pl.String, nullable=False),
        "is_test_data": pa.Column(pl.Boolean, nullable=False),
    }
    checks = [
        _row_check(nn("available_at") >= nn("period_end"), "available_not_before_period_end"),
        _row_check(
            nn("available_at_estimated") == (nn("available_at_source") == "estimated_conservative"),
            "estimated_flag_matches_source",
        ),
        _row_check(
            (nn("available_at_source") == "invented_test") == nn("is_test_data"),
            "invented_date_only_in_test_data",
        ),
    ]
    return pa.DataFrameSchema(
        cols,
        checks=checks,
        unique=["source_filing_id"],
        strict=True,
        ordered=False,
        name="fundamentals_filings",
    )


def validate_fundamentals_reported(df: pl.DataFrame, as_of: dt.date) -> ContractResult:
    """Valida ``fundamentals_reported``; lanza ``DataContractError`` ante un fallo de error."""
    failures = _failures(_fundamentals_error_schema(as_of), df)
    if failures.height:
        raise DataContractError("fundamentals_reported", failures)
    warn = _failures(_fundamentals_warning_schema(), df)
    return ContractResult(
        "fundamentals_reported", FUNDAMENTALS_SCHEMA_VERSION, df.height, _summarize(warn)
    )


def validate_fundamentals_filings(df: pl.DataFrame, as_of: dt.date) -> ContractResult:
    failures = _failures(_filings_error_schema(as_of), df)
    if failures.height:
        raise DataContractError("fundamentals_filings", failures)
    return ContractResult(
        "fundamentals_filings", FUNDAMENTALS_SCHEMA_VERSION, df.height, _empty_warnings()
    )
