"""Acciones = capital escriturado ÷ valor nominal (ADR 0065, ruta sin fuente de pago).

La taxonomía de la CNMV da el capital escriturado en euros y no el número de acciones. Con el valor
nominal vigente en la fecha de referencia del capital, ``shares = capital / nominal``. Entrada:

* capital: ``company_id, as_of_date, available_at, capital_value`` (+ ``available_at_estimated``,
  ``is_test_data`` opcionales).
* nominal: ``company_id, valid_from, nominal_value``: el nominal vale desde ``valid_from`` hasta el
  siguiente cambio. Si hay un split o un contrasplit, el nominal cambia en esa fecha.

El nominal que se usa es el último con ``valid_from <= as_of_date``: la cifra queda en la base de
splits de su ``as_of_date``, como exige el contrato. Las filas sin nominal vigente o con valores no
positivos se rechazan con su motivo; no se inventa nada. La salida es una tabla
``shares_outstanding`` del contrato de entrada (``shares_source = capital_over_nominal``).
"""

from __future__ import annotations

from typing import Any

import polars as pl

CAPITAL_REQUIRED = ("company_id", "as_of_date", "available_at", "capital_value")
NOMINAL_REQUIRED = ("company_id", "valid_from", "nominal_value")
OUTPUT_COLUMNS = (
    "company_id",
    "available_at",
    "shares",
    "as_of_date",
    "shares_source",
    "nominal_value",
    "capital_value",
    "available_at_estimated",
    "is_test_data",
)
SOURCE = "capital_over_nominal"
REASON_NO_NOMINAL = "sin nominal vigente en as_of_date"
REASON_BAD_VALUE = "capital o nominal no positivo o nulo"
REASON_DUPLICATE = "capital duplicado para la misma empresa y as_of_date con distinto importe"


def derive_shares(
    capital: pl.DataFrame, nominal: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """``(acciones, rechazadas, resumen)``."""
    for name, df, req in (
        ("capital", capital, CAPITAL_REQUIRED),
        ("nominal", nominal, NOMINAL_REQUIRED),
    ):
        miss = [c for c in req if c not in df.columns]
        if miss:
            raise ValueError(f"faltan columnas en {name}: {miss}")
    cap = capital.with_columns(
        (
            pl.col("available_at_estimated")
            if "available_at_estimated" in capital.columns
            else pl.lit(False)
        )
        .fill_null(False)
        .alias("available_at_estimated"),
        (pl.col("is_test_data") if "is_test_data" in capital.columns else pl.lit(False))
        .fill_null(False)
        .alias("is_test_data"),
    ).select(*CAPITAL_REQUIRED, "available_at_estimated", "is_test_data")
    nom = nominal.select(*NOMINAL_REQUIRED).sort("company_id", "valid_from")
    dup_nom = nom.select("company_id", "valid_from").is_duplicated().any()
    if dup_nom:
        raise ValueError("nominal con la misma empresa y valid_from repetidos")
    cap = cap.with_row_index("_i").sort("company_id", "as_of_date")
    joined = cap.join_asof(
        nom, left_on="as_of_date", right_on="valid_from", by="company_id", strategy="backward"
    ).sort("_i")
    bad_value = (
        pl.col("capital_value").is_null()
        | ~(pl.col("capital_value") > 0)
        | (pl.col("nominal_value").is_not_null() & ~(pl.col("nominal_value") > 0))
    )
    reason = (
        pl.when(bad_value)
        .then(pl.lit(REASON_BAD_VALUE))
        .when(pl.col("nominal_value").is_null())
        .then(pl.lit(REASON_NO_NOMINAL))
        .otherwise(None)
        .alias("reason")
    )
    judged = joined.with_columns(reason)
    # mismo (empresa, as_of_date) con importes distintos: ambiguo, se rechaza
    amb = (
        judged.filter(pl.col("reason").is_null())
        .group_by("company_id", "as_of_date")
        .agg(pl.col("capital_value").n_unique().alias("n"))
        .filter(pl.col("n") > 1)
        .select("company_id", "as_of_date")
    )
    judged = judged.join(
        amb.with_columns(pl.lit(True).alias("_amb")), on=["company_id", "as_of_date"], how="left"
    )
    judged = judged.with_columns(
        pl.when(pl.col("_amb").fill_null(False) & pl.col("reason").is_null())
        .then(pl.lit(REASON_DUPLICATE))
        .otherwise(pl.col("reason"))
        .alias("reason")
    ).drop("_amb")
    rejected = judged.filter(pl.col("reason").is_not_null()).select(
        "company_id", "as_of_date", "available_at", "capital_value", "nominal_value", "reason"
    )
    ok = (
        judged.filter(pl.col("reason").is_null())
        .unique(["company_id", "as_of_date", "available_at"], keep="first")
        .with_columns(
            (pl.col("capital_value") / pl.col("nominal_value")).alias("shares"),
            pl.lit(SOURCE).alias("shares_source"),
        )
        .select(*OUTPUT_COLUMNS)
        .sort("company_id", "available_at")
    )
    summary = {
        "capital_rows": capital.height,
        "derived": ok.height,
        "rejected": rejected.height,
        "rejected_by_reason": {
            r["reason"]: r["len"] for r in rejected.group_by("reason").len().to_dicts()
        },
        "companies": ok["company_id"].n_unique(),
    }
    return ok, rejected, summary
