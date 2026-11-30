"""Fundamentales en el dataset: rango transversal por fecha e imputación (FS-5, ADR 0058).

Une, sin lógica as-of, la salida de ``features.fundamentals.fundamental_features`` (ya alineada por
``available_at`` en ``transform/``) al dataset del corte vertical por la clave exacta
``(company_id, date)`` y añade, para cada una de las ocho features cerradas (ADR 0051):

* ``<f>_rank``: rango transversal por fecha en [-0,5, 0,5] (``transform.normalize.rank_normalize``,
  ADR 0024). **Sin estado**: solo mira filas de la misma fecha. Se calcula sobre las filas del
  dataset (miembros del índice en ``t``) con la feature no nula; un nulo sigue nulo y no cuenta.
  Con menos de ``min_names`` valores válidos en la fecha, el rango queda nulo ese día.
* ``<f>_status``: estado del nulo (``ok``, ``no_report``, ``stale``, ``not_applicable``,
  ``not_reported``, ``denominator_non_positive``...), para distinguir los tipos de nulo.

La imputación **no** ocurre aquí: es un transformador con ``fit`` (``training.ridge.MedianImputer``,
mediana del train de cada fold sobre los rangos) y viaja con el modelo. Este módulo solo deja los
nulos como nulos. No toca ``usable``, ``has_all_features`` ni ``date_ok``: un fundamental ausente no
quita filas (los árboles aceptan NaN y Ridge imputa). Los indicadores de nulo (``*_status``) son
diagnóstico, no columnas del modelo: la lista de features es cerrada (ADR 0051). Solo polars.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import polars as pl

from stockpredictor.features import fundamentals as ff
from stockpredictor.quality import dataset_schemas as ds
from stockpredictor.transform.normalize import rank_normalize

FUND_FEATURES = ff.FEATURE_NAMES
FUND_RANK_COLUMNS = tuple(f"{f}_rank" for f in FUND_FEATURES)
FUND_STATUS_COLUMNS = ff.STATUS_COLUMNS
FUND_COLUMNS = ("is_financial", *FUND_FEATURES, *FUND_RANK_COLUMNS, *FUND_STATUS_COLUMNS)


class FundamentalsAttachError(ValueError):
    """Las features de fundamentales no cubren las claves del dataset."""


def attach_fundamentals(dataset: pl.DataFrame, feats: pl.DataFrame, min_names: int) -> pl.DataFrame:
    """Añade al dataset ``FUND_COLUMNS``. ``feats``: salida de ``fundamental_features``.

    Exige que ``feats`` traiga todas las claves ``(company_id, date)`` del dataset (la alineación
    se pidió para esas claves); no se rellenan filas inventadas.
    """
    missing = [c for c in ("company_id", "date", "is_financial", *FUND_FEATURES) if c not in feats]
    if missing:
        raise FundamentalsAttachError(f"faltan columnas en las features: {missing}")
    clash = [c for c in FUND_COLUMNS if c in dataset.columns]
    if clash:
        raise FundamentalsAttachError(f"el dataset ya trae columnas de fundamentales: {clash}")
    keys = ["company_id", "date"]
    right = feats.select(*keys, "is_financial", *FUND_FEATURES, *FUND_STATUS_COLUMNS)
    if right.select(keys).is_duplicated().any():
        raise FundamentalsAttachError("claves duplicadas en las features de fundamentales")
    absent = dataset.select(keys).join(right.select(keys), on=keys, how="anti")
    if absent.height:
        raise FundamentalsAttachError(f"{absent.height} claves del dataset sin features")
    joined = dataset.join(right, on=keys, how="left")
    ranked = rank_normalize(
        joined.select(*keys, *FUND_FEATURES), FUND_FEATURES, "date", min_names=min_names
    ).rename({f: f"{f}_rank" for f in FUND_FEATURES})
    out = joined.join(ranked, on=keys, how="left")
    out = out.select(*dataset.columns, *FUND_COLUMNS)
    ds.validate_fundamentals(out)
    return out


def candidate_columns(pre_phase2: dict[str, Any], candidate_id: str) -> tuple[str, ...]:
    """Columnas ``*_rank`` de un candidato pre-registrado (``phase2_signal.candidates``).

    Una feature técnica ``f`` es ``f_rank``; una de fundamentales, también. Falla si el candidato
    no está firmado o pide una feature fuera de las listas cerradas.
    """
    from stockpredictor.features.technical import TECHNICAL_FEATURES

    for c in pre_phase2["candidates"]:
        if c["id"] == candidate_id:
            cols = []
            for f in c["features"]:
                if f not in (*TECHNICAL_FEATURES, *FUND_FEATURES):
                    raise KeyError(f"feature fuera de las listas cerradas: {f}")
                cols.append(f"{f}_rank")
            return tuple(cols)
    raise KeyError(f"candidato no pre-registrado: {candidate_id}")


def _null_share(df: pl.DataFrame, column: str) -> float:
    return df[column].null_count() / df.height if df.height else 0.0


def imputation_share(
    train: pl.DataFrame, test: pl.DataFrame, columns: Sequence[str]
) -> pl.DataFrame:
    """Fracción de nulos (los que se imputarán) por columna en train y test de un fold."""
    rows = [
        {
            "column": c,
            "train_null_share": _null_share(train, c),
            "test_null_share": _null_share(test, c),
        }
        for c in columns
    ]
    return pl.DataFrame(
        rows,
        schema={"column": pl.String, "train_null_share": pl.Float64, "test_null_share": pl.Float64},
    )
