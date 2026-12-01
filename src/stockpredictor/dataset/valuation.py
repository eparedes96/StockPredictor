"""Valoraciones en el dataset: rango transversal por fecha (ADR 0065, ADR 0024).

Une, sin lógica as-of, la salida de ``features.valuation.valuation_features`` (acciones, cierre
real, dividendos y fundamentales ya alineados por ``available_at`` en ``transform/``) al dataset
del corte vertical por la clave exacta ``(company_id, date)``. Añade, para cada una de las cinco
features cerradas (``configs/valuation.yaml``):

* ``<f>_rank``: rango transversal por fecha en [-0,5, 0,5], sin estado (solo mira la misma fecha).
* ``<f>_status``: estado del nulo (distingue «no aplica», «no reportado», denominador no positivo,
  sin cierre real, sin acciones...).

La imputación no ocurre aquí (es un transformador con ``fit`` y viaja con el modelo). ``market_cap``
va como diagnóstico (tamaño y cobertura): no es una columna del modelo. El módulo escribe
``valuation.parquet`` junto al dataset y lo anota en su manifiesto sin cambiar ``dataset_hash``.
Solo polars.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.features import valuation as fv
from stockpredictor.quality import dataset_schemas as ds
from stockpredictor.transform import fundamentals as fu
from stockpredictor.transform import valuation as tv
from stockpredictor.transform.normalize import rank_normalize

VAL_FEATURES = fv.FEATURE_NAMES
VAL_RANK_COLUMNS = tuple(f"{f}_rank" for f in VAL_FEATURES)
VAL_STATUS_COLUMNS = fv.STATUS_COLUMNS
VAL_COLUMNS = ("market_cap", *VAL_FEATURES, *VAL_RANK_COLUMNS, *VAL_STATUS_COLUMNS)
VALUATION_FILE = "valuation.parquet"
MANIFEST_FILE = "manifest.json"
KEYS = ("company_id", "date")


class ValuationAttachError(ValueError):
    """Las valoraciones no cubren las claves del dataset o chocan con columnas existentes."""


def build_table(
    dataset: pl.DataFrame,
    reported: pl.DataFrame,
    shares: pl.DataFrame,
    close_raw: pl.DataFrame,
    prices: pl.DataFrame,
    events: pl.DataFrame | None,
    sessions: list[dt.date],
    financial: set[str],
    fund_params: Any,
    val_params: tv.ValuationParams,
    min_names: int,
) -> pl.DataFrame:
    """``(company_id, date)`` + ``VAL_COLUMNS`` para todas las claves del dataset.

    ``prices``: ``company_id, date, close_split_adjusted``. ``close_raw``: ``company_id, date,
    close_raw`` (+ origen). La alineación as-of vive en ``transform``; aquí solo se orquesta.
    """
    clash = [c for c in VAL_COLUMNS if c in dataset.columns]
    if clash:
        raise ValuationAttachError(f"el dataset ya trae columnas de valoración: {clash}")
    keys = dataset.select(*KEYS)
    if keys.is_duplicated().any():
        raise ValuationAttachError("claves duplicadas en el dataset")
    aligned = fu.align_fundamentals(reported, keys, sessions, fund_params)
    sh = tv.align_shares(shares, keys, sessions, events, val_params)
    div = tv.dividends_ttm(events, keys, val_params.dividend_window_days)
    joined = (
        aligned.join(sh, on=list(KEYS), how="left")
        .join(close_raw.select(*KEYS, "close_raw"), on=list(KEYS), how="left")
        .join(prices.select(*KEYS, "close_split_adjusted"), on=list(KEYS), how="left")
        .join(div, on=list(KEYS), how="left")
    )
    feats = fv.valuation_features(joined, financial)
    absent = keys.join(feats.select(*KEYS), on=list(KEYS), how="anti")
    if absent.height:
        raise ValuationAttachError(f"{absent.height} claves del dataset sin valoraciones")
    right = feats.select(*KEYS, "market_cap", *VAL_FEATURES, *VAL_STATUS_COLUMNS)
    ranked = rank_normalize(
        right.select(*KEYS, *VAL_FEATURES), VAL_FEATURES, "date", min_names=min_names
    ).rename({f: f"{f}_rank" for f in VAL_FEATURES})
    out = right.join(ranked, on=list(KEYS), how="left").select(*KEYS, *VAL_COLUMNS)
    ds.validate_valuation(out)
    return out


def write_table(dataset_dir: Path, table: pl.DataFrame, source: dict[str, Any]) -> None:
    """Escribe ``valuation.parquet`` junto al dataset y lo anota en su manifiesto."""
    ds.validate_valuation(table)
    table.sort(*KEYS).write_parquet(dataset_dir / VALUATION_FILE)
    mpath = dataset_dir / MANIFEST_FILE
    manifest = json.loads(mpath.read_text(encoding="utf8"))
    manifest["valuation"] = {
        **source,
        "file": VALUATION_FILE,
        "rows": table.height,
        "sha256": sha256_file(dataset_dir / VALUATION_FILE),
    }
    mpath.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf8")


def read_table(dataset_dir: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Lee y verifica la tabla de valoraciones de un dataset (sha256 y contrato)."""
    manifest = json.loads((dataset_dir / MANIFEST_FILE).read_text(encoding="utf8"))
    meta = manifest.get("valuation")
    if not meta:
        raise ValuationAttachError(f"{dataset_dir}: el dataset no trae valoraciones")
    if sha256_file(dataset_dir / VALUATION_FILE) != meta["sha256"]:
        raise ValuationAttachError(f"{dataset_dir}: valuation.parquet no coincide")
    table = pl.read_parquet(dataset_dir / VALUATION_FILE)
    ds.validate_valuation(table)
    return table, meta
