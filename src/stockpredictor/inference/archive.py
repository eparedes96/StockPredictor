"""Almacén añadir-solo de predicciones (CV-4, ADR 0043).

Parquet particionado por fecha de decisión: ``<root>/decision_date=AAAA-MM-DD/part-*.parquet``.
Nunca se reescribe un archivo existente. La primera predicción de una clave
(``quality.predictions.KEY``) manda: si llega otra para la misma clave,

* idéntica en sus columnas deterministas -> se ignora (``skipped_identical``);
* distinta con el mismo ``data_hash`` -> error (generación no determinista);
* distinta con otro ``data_hash`` -> se conserva la original y se cuenta (``skipped_other_data``):
  el archivo es evidencia hacia delante y no se corrige a posteriori.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from stockpredictor.quality import predictions as pq


class ArchiveConflictError(RuntimeError):
    """La misma clave y los mismos datos dieron una predicción distinta."""


@dataclass(frozen=True)
class AppendResult:
    written: int
    skipped_identical: int
    skipped_other_data: int
    files: tuple[Path, ...]


def partition_dir(root: Path, decision_date: object) -> Path:
    return root / f"decision_date={decision_date}"


def read_archive(root: Path) -> pl.DataFrame:
    """Todo el archivo (vacío si no existe). Valida el contrato al leer."""
    files = sorted(root.glob("decision_date=*/part-*.parquet")) if root.exists() else []
    if not files:
        return pq.empty_predictions()
    df = pl.concat([pl.read_parquet(f) for f in files]).select(list(pq.PREDICTIONS_COLUMNS))
    pq.validate_predictions_archive(df)
    return df


def append(root: Path, new: pl.DataFrame) -> AppendResult:
    """Añade ``new`` al archivo sin duplicar claves. ``new`` ya cumple el contrato."""
    pq.validate_predictions_archive(new)
    if new.height == 0:
        return AppendResult(0, 0, 0, ())
    existing = pl.concat(
        [
            pl.read_parquet(f)
            for d in new["decision_date"].unique().to_list()
            for f in sorted(partition_dir(root, d).glob("part-*.parquet"))
        ]
        or [pq.empty_predictions()]
    ).select(list(pq.PREDICTIONS_COLUMNS))
    joined = new.join(existing, on=pq.KEY, how="left", suffix="_old")
    has_old = pl.col("data_hash_old").is_not_null()
    same_data = pl.col("data_hash") == pl.col("data_hash_old")
    same_content = pl.all_horizontal(
        [pl.col(c).eq_missing(pl.col(f"{c}_old")) for c in pq.CONTENT_COLUMNS if c not in pq.KEY]
    )
    bad = joined.filter(has_old & same_data & ~same_content)
    if bad.height:
        raise ArchiveConflictError(
            f"{bad.height} predicciones distintas con la misma clave y los mismos datos "
            f"(p. ej. {bad.select(pq.KEY).row(0)})"
        )
    identical = joined.filter(has_old & same_data & same_content).height
    other = joined.filter(has_old & ~same_data).height
    fresh = joined.filter(~has_old).select(list(pq.PREDICTIONS_COLUMNS))
    files: list[Path] = []
    for (d,), part in fresh.group_by("decision_date", maintain_order=True):
        pdir = partition_dir(root, d)
        pdir.mkdir(parents=True, exist_ok=True)
        seq = len(list(pdir.glob("part-*.parquet")))
        name = f"part-{seq:04d}-{part['data_hash'][0][:8]}.parquet"
        tmp = pdir / f".{name}.part"
        part.write_parquet(tmp)
        os.replace(tmp, pdir / name)
        files.append(pdir / name)
    return AppendResult(fresh.height, identical, other, tuple(files))
