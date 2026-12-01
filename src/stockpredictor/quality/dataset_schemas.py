"""Contratos de datos (pandera.polars) de las tablas del dataset (CV-5, ADR 0043).

Dos tablas con la misma clave ``(company_id, date)``:

* ``dataset_features``: ``price_quality`` en ``t``, las ocho técnicas crudas, sus rangos
  transversales y las señales de baseline.
* ``dataset_targets``: calendario de la etiqueta, ``y``, ``y_med``, ``y_cs``, procedencia del
  precio y máscaras de elegibilidad.

Una violación de nivel error rechaza la tabla (``DataContractError``). Los contratos se validan al
ensamblar, al escribir y al leer. ``DATASET_SCHEMA_VERSION`` viaja en el manifiesto; subirlo es un
cambio de contrato y exige un ADR. Solo polars.
"""

from __future__ import annotations

import pandera.polars as pa
import polars as pl

from stockpredictor.features.technical import TECHNICAL_FEATURES
from stockpredictor.quality.schemas import PRICE_QUALITY, DataContractError, _failures, _row_check
from stockpredictor.transform.target import REASON_OK, REASONS

DATASET_SCHEMA_VERSION = "1"
KEY = ("company_id", "date")
FEATURE_PRICE_QUALITY = (*PRICE_QUALITY, "no_price")  # no_price = miembro sin precio en t
RANK_COLUMNS = tuple(f"{f}_rank" for f in TECHNICAL_FEATURES)
BASELINE_COLUMNS = ("reversal_1m", "low_vol_60")
TARGET_KINDS = ("adj_close", "close_split_adjusted", "close_raw")
Y_ABS_MAX = 10.0  # |ln retorno| a N días por encima de esto es un error de datos, no un retorno
RANK_TOL = 1e-9


def _finite(name: str) -> pa.Check:
    c = pl.col(name)
    return _row_check(c.is_finite(), f"{name}_is_finite")


def features_schema() -> pa.DataFrameSchema:
    cols: dict[str, pa.Column] = {
        "company_id": pa.Column(pl.String, nullable=False),
        "date": pa.Column(pl.Date, nullable=False),
        "price_quality": pa.Column(pl.String, pa.Check.isin(FEATURE_PRICE_QUALITY), nullable=False),
    }
    for f in (*TECHNICAL_FEATURES, *BASELINE_COLUMNS):
        cols[f] = pa.Column(pl.Float64, _finite(f), nullable=True)
    for r in RANK_COLUMNS:
        cols[r] = pa.Column(
            pl.Float64,
            [_finite(r), pa.Check.in_range(-0.5 - RANK_TOL, 0.5 + RANK_TOL)],
            nullable=True,
        )
    # un rango solo existe si existe la técnica
    checks = [
        _row_check(
            pl.when(pl.col(r).is_not_null()).then(pl.col(f).is_not_null()).otherwise(True),
            f"{r}_requires_{f}",
        )
        for f, r in zip(TECHNICAL_FEATURES, RANK_COLUMNS, strict=True)
    ]
    return pa.DataFrameSchema(
        cols, checks=checks, unique=list(KEY), strict=True, ordered=False, name="dataset_features"
    )


def targets_schema() -> pa.DataFrameSchema:
    cols: dict[str, pa.Column] = {
        "company_id": pa.Column(pl.String, nullable=False),
        "date": pa.Column(pl.Date, nullable=False),
        "si": pa.Column(pl.Int64, nullable=False),
        "entry_date": pa.Column(pl.Date, nullable=True),
        "label_end_date": pa.Column(pl.Date, nullable=True),
        "label_available": pa.Column(pl.Boolean, nullable=False),
        "y": pa.Column(pl.Float64, _finite("y"), nullable=True),
        "y_med": pa.Column(pl.Float64, _finite("y_med"), nullable=True),
        "y_cs": pa.Column(pl.Float64, _finite("y_cs"), nullable=True),
        "n_valid": pa.Column(pl.UInt32, nullable=False),
        "target_price_kind": pa.Column(pl.String, pa.Check.isin(TARGET_KINDS), nullable=True),
        "target_close_only": pa.Column(pl.Boolean, nullable=True),
        "exit_reason": pa.Column(pl.String, pa.Check.isin(REASONS), nullable=False),
        "has_all_features": pa.Column(pl.Boolean, nullable=False),
        "n_eligible": pa.Column(pl.UInt32, nullable=False),
        "date_ok": pa.Column(pl.Boolean, nullable=False),
        "usable": pa.Column(pl.Boolean, nullable=False),
        "usable_adj_only": pa.Column(pl.Boolean, nullable=False),
    }
    c = pl.col
    checks = [
        _row_check(c("y").abs() <= Y_ABS_MAX, "y_is_a_plausible_log_return"),
        # y_cs = y - y_med (ADR 0029)
        _row_check(
            pl.when(c("y_cs").is_not_null())
            .then(c("y").is_not_null() & ((c("y_cs") - (c("y") - c("y_med"))).abs() < 1e-9))
            .otherwise(True),
            "y_cs_is_y_minus_y_med",
        ),
        _row_check(
            pl.when(c("y_cs").is_not_null()).then(c("y_med").is_not_null()).otherwise(True),
            "y_cs_requires_y_med",
        ),
        # y no nulo si y solo si exit_reason = ok, y con procedencia
        _row_check(
            (c("exit_reason") == REASON_OK) == c("y").is_not_null(), "y_present_iff_reason_ok"
        ),
        _row_check(
            c("target_price_kind").is_not_null() == c("y").is_not_null(),
            "price_kind_present_iff_y",
        ),
        _row_check(
            c("target_close_only").is_not_null() == c("y").is_not_null(),
            "close_only_flag_present_iff_y",
        ),
        # calendario de la etiqueta: entrada después de t, salida no antes de la entrada
        _row_check(
            pl.when(c("entry_date").is_not_null())
            .then((c("entry_date") > c("date")) & (c("label_end_date") >= c("entry_date")))
            .otherwise(True),
            "label_calendar_is_ordered",
        ),
        _row_check(
            c("label_available") == c("entry_date").is_not_null(), "label_available_matches_entry"
        ),
        _row_check(
            pl.when(~c("label_available")).then(c("y").is_null()).otherwise(True),
            "immature_label_has_no_y",
        ),
        # una fila utilizable lo es por las cuatro razones y solo por ellas
        _row_check(
            c("usable")
            == (
                c("label_available")
                & c("y_cs").is_not_null()
                & c("has_all_features")
                & c("date_ok")
            ),
            "usable_is_the_conjunction_of_masks",
        ),
        _row_check(
            c("usable_adj_only") == (c("usable") & ~c("target_close_only").fill_null(False)),
            "usable_adj_only_excludes_close_only_targets",
        ),
    ]
    return pa.DataFrameSchema(
        cols, checks=checks, unique=list(KEY), strict=True, ordered=False, name="dataset_targets"
    )


FEATURE_COLUMNS = (
    "company_id",
    "date",
    "price_quality",
    *TECHNICAL_FEATURES,
    *RANK_COLUMNS,
    *BASELINE_COLUMNS,
)
TARGET_COLUMNS = (
    "company_id",
    "date",
    "si",
    "entry_date",
    "label_end_date",
    "label_available",
    "y",
    "y_med",
    "y_cs",
    "n_valid",
    "target_price_kind",
    "target_close_only",
    "exit_reason",
    "has_all_features",
    "n_eligible",
    "date_ok",
    "usable",
    "usable_adj_only",
)


def fundamentals_schema() -> pa.DataFrameSchema:
    """Columnas de fundamentales añadidas al dataset (FS-5, ADR 0058): valor, rango y estado."""
    from stockpredictor.features import fundamentals as ff

    cols: dict[str, pa.Column] = {
        "company_id": pa.Column(pl.String, nullable=False),
        "date": pa.Column(pl.Date, nullable=False),
        "is_financial": pa.Column(pl.Boolean, nullable=False),
    }
    for f in ff.FEATURE_NAMES:
        cols[f] = pa.Column(pl.Float64, _finite(f), nullable=True)
        cols[f"{f}_rank"] = pa.Column(
            pl.Float64,
            [_finite(f"{f}_rank"), pa.Check.in_range(-0.5 - RANK_TOL, 0.5 + RANK_TOL)],
            nullable=True,
        )
        cols[f"{f}_status"] = pa.Column(pl.String, pa.Check.isin(ff.STATUSES), nullable=False)
    checks = [
        _row_check(
            pl.when(pl.col(f"{f}_rank").is_not_null())
            .then(pl.col(f).is_not_null())
            .otherwise(True),
            f"{f}_rank_requires_{f}",
        )
        for f in ff.FEATURE_NAMES
    ] + [
        # un valor presente solo es posible con estado ok (el resto de estados anulan la feature)
        _row_check(
            pl.when(pl.col(f).is_not_null()).then(pl.col(f"{f}_status") == "ok").otherwise(True),
            f"{f}_present_implies_status_ok",
        )
        for f in ff.FEATURE_NAMES
    ]
    return pa.DataFrameSchema(
        cols,
        checks=checks,
        unique=list(KEY),
        strict=True,
        ordered=False,
        name="dataset_fundamentals",
    )


def valuation_schema() -> pa.DataFrameSchema:
    """Columnas de valoración añadidas al dataset (ADR 0065): valor, rango y estado."""
    from stockpredictor.features import valuation as fv

    cols: dict[str, pa.Column] = {
        "company_id": pa.Column(pl.String, nullable=False),
        "date": pa.Column(pl.Date, nullable=False),
        "market_cap": pa.Column(pl.Float64, [_finite("market_cap")], nullable=True),
    }
    for f in fv.FEATURE_NAMES:
        cols[f] = pa.Column(pl.Float64, _finite(f), nullable=True)
        cols[f"{f}_rank"] = pa.Column(
            pl.Float64,
            [_finite(f"{f}_rank"), pa.Check.in_range(-0.5 - RANK_TOL, 0.5 + RANK_TOL)],
            nullable=True,
        )
        cols[f"{f}_status"] = pa.Column(pl.String, pa.Check.isin(fv.STATUSES), nullable=False)
    checks = [
        _row_check(
            pl.when(pl.col(f"{f}_rank").is_not_null())
            .then(pl.col(f).is_not_null())
            .otherwise(True),
            f"{f}_rank_requires_{f}",
        )
        for f in fv.FEATURE_NAMES
    ] + [
        _row_check(
            pl.when(pl.col(f).is_not_null()).then(pl.col(f"{f}_status") == "ok").otherwise(True),
            f"{f}_present_implies_status_ok",
        )
        for f in fv.FEATURE_NAMES
    ]
    return pa.DataFrameSchema(
        cols,
        checks=checks,
        unique=list(KEY),
        strict=True,
        ordered=False,
        name="dataset_valuation",
    )


def validate_fundamentals(df: pl.DataFrame) -> None:
    """Valida las columnas de fundamentales de un dataset ampliado (FS-5)."""
    from stockpredictor.features import fundamentals as ff

    cols = [
        *KEY,
        "is_financial",
        *ff.FEATURE_NAMES,
        *[f"{f}_rank" for f in ff.FEATURE_NAMES],
        *ff.STATUS_COLUMNS,
    ]
    failures = _failures(fundamentals_schema(), df.select(cols))
    if failures.height:
        raise DataContractError("dataset_fundamentals", failures)


def validate_dataset(df: pl.DataFrame) -> None:
    """Valida las dos tablas del dataset; lanza ``DataContractError`` ante un fallo."""
    for name, schema, cols in (
        ("dataset_features", features_schema(), FEATURE_COLUMNS),
        ("dataset_targets", targets_schema(), TARGET_COLUMNS),
    ):
        missing = [c for c in cols if c not in df.columns]
        if missing:
            raise DataContractError(
                name,
                pl.DataFrame(
                    {
                        "failure_case": missing,
                        "schema_context": ["DataFrameSchema"] * len(missing),
                        "column": missing,
                        "check": ["column_in_dataframe"] * len(missing),
                    }
                ),
            )
        failures = _failures(schema, df.select(cols))
        if failures.height:
            raise DataContractError(name, failures)


def validate_valuation(df: pl.DataFrame) -> None:
    """Valida las columnas de valoración de un dataset ampliado (ADR 0065)."""
    from stockpredictor.features import valuation as fv

    cols = [
        *KEY,
        "market_cap",
        *fv.FEATURE_NAMES,
        *[f"{f}_rank" for f in fv.FEATURE_NAMES],
        *fv.STATUS_COLUMNS,
    ]
    failures = _failures(valuation_schema(), df.select(cols))
    if failures.height:
        raise DataContractError("dataset_valuation", failures)
