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

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.extraction.manifest import sha256_file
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


# --- Tabla de fundamentales junto al dataset (FS-6) -----------------------------------------------

FUNDAMENTALS_FILE = "fundamentals.parquet"
MANIFEST_FILE = "manifest.json"
KEYS = ("company_id", "date")


def build_table(
    dataset: pl.DataFrame,
    reported: pl.DataFrame,
    sessions: list,
    financial: set[str],
    params: Any,
    min_names: int,
) -> pl.DataFrame:
    """``(company_id, date)`` + ``FUND_COLUMNS`` para todas las claves del dataset.

    La alineación as-of ocurre en ``transform.fundamentals.align_fundamentals`` (``available_at``,
    sesión siguiente, versión conocida); aquí solo se orquesta y se aplica ``attach_fundamentals``.
    """
    from stockpredictor.transform import fundamentals as fu

    keys = dataset.select(*KEYS)
    aligned = fu.align_fundamentals(reported, keys, sessions, params)
    feats = ff.fundamental_features(aligned, financial)
    attached = attach_fundamentals(dataset.select(*KEYS), feats, min_names)
    return attached.select(*KEYS, *FUND_COLUMNS)


def write_table(dataset_dir: Path, table: pl.DataFrame, source: dict[str, Any]) -> None:
    """Escribe ``fundamentals.parquet`` junto al dataset y lo anota en su manifiesto.

    No cambia ``dataset_hash`` (el hash cubre solo ``OUTPUT_COLUMNS`` del corte vertical).
    """
    ds.validate_fundamentals(table)
    table.sort(*KEYS).write_parquet(dataset_dir / FUNDAMENTALS_FILE)
    mpath = dataset_dir / MANIFEST_FILE
    manifest = json.loads(mpath.read_text(encoding="utf8"))
    manifest["fundamentals"] = {
        **source,
        "file": FUNDAMENTALS_FILE,
        "rows": table.height,
        "sha256": sha256_file(dataset_dir / FUNDAMENTALS_FILE),
    }
    mpath.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf8")


def read_table(dataset_dir: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Lee y verifica la tabla de fundamentales de un dataset (sha256 y contrato)."""
    manifest = json.loads((dataset_dir / MANIFEST_FILE).read_text(encoding="utf8"))
    meta = manifest.get("fundamentals")
    if not meta:
        raise FundamentalsAttachError(f"{dataset_dir}: el dataset no trae fundamentales")
    if sha256_file(dataset_dir / FUNDAMENTALS_FILE) != meta["sha256"]:
        raise FundamentalsAttachError(f"{dataset_dir}: fundamentals.parquet no coincide")
    table = pl.read_parquet(dataset_dir / FUNDAMENTALS_FILE)
    ds.validate_fundamentals(table)
    return table, meta
