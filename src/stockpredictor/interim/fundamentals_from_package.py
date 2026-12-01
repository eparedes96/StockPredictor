"""Paquete de entrada → interim de fundamentales (ADR 0064, F-3).

Camino de la carga manual para P-FUND: ``fundamentals_reported`` del paquete se convierte en el
mismo interim que produce el lector de la CNMV (``data/interim/fundamentals/<hash>/``), de modo que
``build-dataset --fundamentals-dir`` y ``ablation-fundamentals`` no distinguen el origen. No se
tocan valores, versiones ni fechas: solo se rellenan con ``package`` las columnas de trazabilidad
que el interim legado exige y el contrato de entrada no tiene.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.interim import fundamentals as fu
from stockpredictor.interim import prices as ip
from stockpredictor.interim.from_package import PackageImportError
from stockpredictor.quality import schemas as sc
from stockpredictor.validation import package as pk

ADAPTER_VERSION = "f3.1"
PACKAGE_SOURCE = "package"
REPORTED_FILE = "fundamentals_reported.parquet"


def reported_from_package(rep: pl.DataFrame) -> pl.DataFrame:
    """Tabla del paquete → columnas del interim legado (``sc.FUNDAMENTALS_COLUMNS``)."""
    est = pl.col("available_at_estimated")
    out = rep.with_columns(
        pl.lit(PACKAGE_SOURCE).alias("issuer_code"),
        pl.col("period_end").dt.year().cast(pl.Int64).alias("fiscal_year"),
        pl.when(est)
        .then(pl.lit("estimated_conservative"))
        .otherwise(pl.lit(PACKAGE_SOURCE))
        .alias("available_at_source"),
        pl.format(
            "package:{}:{}:{}:v{}",
            pl.col("company_id"),
            pl.col("scope"),
            pl.col("period_end"),
            pl.col("version"),
        ).alias("source_filing_id"),
        pl.lit(PACKAGE_SOURCE).alias("taxonomy"),
        pl.col("is_restated").fill_null(pl.col("version") > 0),
        pl.when(pl.col("is_test_data"))
        .then(pl.lit("invented_test"))
        .otherwise(pl.lit(PACKAGE_SOURCE))
        .alias("_src"),
    )
    out = out.with_columns(
        pl.when(pl.col("_src") == "invented_test")
        .then(pl.col("_src"))
        .otherwise(pl.col("available_at_source"))
        .alias("available_at_source")
    ).drop("_src", "period_start_derived")
    return out.select(list(sc.FUNDAMENTALS_COLUMNS)).sort(
        "company_id", "scope", "period_end", "period_type", "concept", "version"
    )


def interim_hash(package_hash: str) -> str:
    blob = json.dumps(
        {
            "adapter_version": ADAPTER_VERSION,
            "code_version": fu.CODE_VERSION,
            "schema_version": sc.FUNDAMENTALS_SCHEMA_VERSION,
            "package_hash": package_hash,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def import_fundamentals(package_dir: Path, out_dir: Path) -> Path:
    """Construye ``<out_dir>/<hash>/`` (atómico) y devuelve su ruta.

    Mismas exigencias que ``import_package``: sin errores de L0 y de datos reales. La aptitud
    (perfil P-FUND alcanzado) la comprueba la compuerta de ``build-dataset``."""
    manifest, tables, as_of, _prof, l0 = pk.load_package(package_dir)
    errors = [f.render() for f in l0 if f.severity == "error"]
    if manifest is None or errors or as_of is None:
        raise PackageImportError(
            "paquete inválido (L0): " + "; ".join(errors or ["sin manifiesto"])
        )
    if manifest.get("is_test_data"):
        raise PackageImportError("paquete de prueba (is_test_data): no entra en datos reales")
    if "fundamentals_reported" not in tables:
        raise PackageImportError("el paquete no trae `fundamentals_reported`")
    reported = reported_from_package(tables["fundamentals_reported"])
    sc.validate_fundamentals_reported(reported, as_of)
    h = interim_hash(str(manifest["package_hash"]))
    final, tmp = out_dir / h, out_dir / f".{h}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    reported.write_parquet(tmp / REPORTED_FILE)
    out_manifest: dict[str, Any] = {
        "interim_hash": h,
        "code_version": fu.CODE_VERSION,
        "adapter_version": ADAPTER_VERSION,
        "schema_version": sc.FUNDAMENTALS_SCHEMA_VERSION,
        "inputs": {"snapshot": str(manifest["package_id"]), "provider": PACKAGE_SOURCE},
        "source_package_hash": manifest["package_hash"],
        "universe": {"index_id": manifest["index_id"], "as_of": str(as_of)},
        "outputs": {
            REPORTED_FILE: {"rows": reported.height, "sha256": sha256_file(tmp / REPORTED_FILE)}
        },
        "summary": {
            "rows": reported.height,
            "companies": reported["company_id"].n_unique(),
            "available_at_estimated": int(reported["available_at_estimated"].sum()),
            "rows_restated": int((reported["version"] > 0).sum()),
        },
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_commit": ip._git_commit(),
        "derived": "regenerable desde el paquete; no es fuente de verdad",
    }
    (tmp / ip.MANIFEST_FILE).write_text(
        json.dumps(out_manifest, indent=2, default=str), encoding="utf8"
    )
    if final.exists():
        shutil.rmtree(final)
    tmp.rename(final)
    return final
