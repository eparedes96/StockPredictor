"""Contrato ``predictions_archive`` (CV-4, ADR 0043): una fila por predicción archivada.

Archivo añadir-solo de paper trading. Clave de unicidad: ``(decision_date, company_id,
horizon_days, model_id, model_version)``. ``company_id`` es el de la empresa, o ``__market__`` en
las filas del componente de mercado (una por fecha y horizonte). Mismo estilo que
``quality/schemas.py``: pandera.polars, ``SCHEMA_VERSION`` propio y ``DataContractError``.
"""

from __future__ import annotations

import pandera.polars as pa  # noqa: I001
import polars as pl

from stockpredictor.quality.schemas import DataContractError, _failures, _row_check

PREDICTIONS_SCHEMA_VERSION = "1"
MARKET_COMPANY_ID = "__market__"
PREDICTION_KINDS = ("cs_score", "market_return")
PREDICTION_STATUS = ("pending", "matured")
KEY = ["decision_date", "company_id", "horizon_days", "model_id", "model_version"]

PREDICTIONS_COLUMNS: dict[str, pl.DataType | type[pl.DataType]] = {
    "decision_date": pl.Date,  # sesión t: features con información hasta su cierre
    "data_as_of": pl.Date,  # última sesión del interim usado
    "company_id": pl.String,
    "horizon_days": pl.Int32,
    "model_id": pl.String,
    "model_version": pl.String,
    "snapshot_id": pl.String,  # interim_hash de los precios usados
    "data_hash": pl.String,  # sha256 de prices_daily.parquet
    "prediction": pl.Float64,
    "prediction_kind": pl.String,
    "prediction_rank": pl.Float64,  # rango transversal en [-0,5, 0,5]; nulo en el mercado
    "prediction_status": pl.String,
    "label_end_date_expected": pl.Date,
    "label_end_date_exact": pl.Boolean,
    "made_ex_post": pl.Boolean,  # el interim ya contenía sesiones posteriores a decision_date
    "archived_at": pl.Datetime("us", "UTC"),
    "code_commit": pl.String,
    "is_test_data": pl.Boolean,
    "schema_version": pl.String,
}
# Columnas deterministas (todas menos las de la ejecución): sirven para comparar regeneraciones.
CONTENT_COLUMNS = [c for c in PREDICTIONS_COLUMNS if c not in ("archived_at", "code_commit")]


def _schema() -> pa.DataFrameSchema:
    nn = pl.col
    cols = {
        "decision_date": pa.Column(pl.Date, nullable=False),
        "data_as_of": pa.Column(pl.Date, nullable=False),
        "company_id": pa.Column(pl.String, nullable=False),
        "horizon_days": pa.Column(pl.Int32, pa.Check.gt(0), nullable=False),
        "model_id": pa.Column(pl.String, nullable=False),
        "model_version": pa.Column(pl.String, nullable=False),
        "snapshot_id": pa.Column(pl.String, nullable=False),
        "data_hash": pa.Column(pl.String, nullable=False),
        "prediction": pa.Column(pl.Float64, nullable=False),
        "prediction_kind": pa.Column(pl.String, pa.Check.isin(PREDICTION_KINDS), nullable=False),
        "prediction_rank": pa.Column(pl.Float64, pa.Check.in_range(-0.5, 0.5), nullable=True),
        "prediction_status": pa.Column(pl.String, pa.Check.isin(PREDICTION_STATUS), nullable=False),
        "label_end_date_expected": pa.Column(pl.Date, nullable=False),
        "label_end_date_exact": pa.Column(pl.Boolean, nullable=False),
        "made_ex_post": pa.Column(pl.Boolean, nullable=False),
        "archived_at": pa.Column(pl.Datetime("us", "UTC"), nullable=False),
        "code_commit": pa.Column(pl.String, nullable=True),
        "is_test_data": pa.Column(pl.Boolean, nullable=False),
        "schema_version": pa.Column(pl.String, pa.Check.eq(PREDICTIONS_SCHEMA_VERSION)),
    }
    checks = [
        _row_check(nn("data_as_of") >= nn("decision_date"), "data_as_of_not_before_decision"),
        _row_check(nn("label_end_date_expected") > nn("decision_date"), "label_end_after_decision"),
        _row_check(
            (nn("prediction_status") == "matured").not_() | nn("label_end_date_exact"),
            "matured_requires_exact_label_end",
        ),
        _row_check(
            (nn("prediction_kind") == "market_return").not_()
            | (nn("company_id") == MARKET_COMPANY_ID),
            "market_rows_use_market_company_id",
        ),
        _row_check(
            (nn("company_id") != MARKET_COMPANY_ID) | (nn("prediction_kind") == "market_return"),
            "market_company_id_only_for_market_rows",
        ),
        _row_check(nn("prediction").is_finite(), "prediction_is_finite"),
    ]
    return pa.DataFrameSchema(
        cols, checks=checks, unique=KEY, strict=True, name="predictions_archive"
    )


def empty_predictions() -> pl.DataFrame:
    return pl.DataFrame(schema=PREDICTIONS_COLUMNS)


def validate_predictions_archive(df: pl.DataFrame) -> None:
    """Lanza ``DataContractError`` si ``df`` incumple el contrato."""
    failures = _failures(_schema(), df)
    if failures.height:
        raise DataContractError("predictions_archive", failures)
