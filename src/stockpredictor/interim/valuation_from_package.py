"""Paquete de entrada P-VAL → interim de valoraciones (ADR 0065).

Deja en ``data/interim/valuation/<hash>/`` lo que las valoraciones necesitan y el interim de precios
no trae: el recuento de acciones (``shares_outstanding``) y ``close_raw`` con su origen
(``observed`` o ``reconstructed``). No se tocan valores. La reconstrucción de ``close_raw`` es
opcional (``reconstruct=True``): invierte el ajuste por splits del proveedor solo donde falta el
cierre observado y queda marcada. La aptitud (perfil P-VAL alcanzado) la comprueba la compuerta de
``build-dataset``; aquí solo se exige un paquete válido y real.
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
from stockpredictor.interim import prices as ip
from stockpredictor.interim.from_package import PackageImportError
from stockpredictor.transform import valuation as tv
from stockpredictor.validation import package as pk

ADAPTER_VERSION = "pval1.0"
SHARES_FILE = "shares_outstanding.parquet"
CLOSE_RAW_FILE = "close_raw.parquet"
SHARES_COLUMNS = (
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


def interim_hash(package_hash: str, reconstruct: bool) -> str:
    blob = json.dumps(
        {
            "adapter_version": ADAPTER_VERSION,
            "package_hash": package_hash,
            "reconstruct": reconstruct,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def import_valuation(package_dir: Path, out_dir: Path, reconstruct: bool = False) -> Path:
    """Construye ``<out_dir>/<hash>/`` (atómico) y devuelve su ruta."""
    manifest, tables, as_of, _prof, l0 = pk.load_package(package_dir)
    errors = [f.render() for f in l0 if f.severity == "error"]
    if manifest is None or errors or as_of is None:
        raise PackageImportError(
            "paquete inválido (L0): " + "; ".join(errors or ["sin manifiesto"])
        )
    if manifest.get("is_test_data"):
        raise PackageImportError("paquete de prueba (is_test_data): no entra en datos reales")
    if "shares_outstanding" not in tables:
        raise PackageImportError("el paquete no trae `shares_outstanding`")
    shares = (
        tables["shares_outstanding"].select(list(SHARES_COLUMNS)).sort("company_id", "available_at")
    )
    events = tables.get("price_adjustment_events")
    close = tv.close_raw_with_origin(tables["prices_daily"], events, reconstruct)
    h = interim_hash(str(manifest["package_hash"]), reconstruct)
    final, tmp = out_dir / h, out_dir / f".{h}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    shares.write_parquet(tmp / SHARES_FILE)
    close.write_parquet(tmp / CLOSE_RAW_FILE)
    origins = close.group_by("close_raw_origin").len()
    prov = manifest.get("provenance") or {}
    out_manifest: dict[str, Any] = {
        "interim_hash": h,
        "adapter_version": ADAPTER_VERSION,
        "source_package_hash": manifest["package_hash"],
        "inputs": {"snapshot": str(manifest["package_id"])},
        "universe": {"index_id": manifest["index_id"], "as_of": str(as_of)},
        "reconstruct_close_raw": reconstruct,
        "provenance": {
            "close_raw_origin_mix": prov.get("close_raw_origin_mix"),
            "shares_origin": prov.get("shares_origin"),
        },
        "outputs": {
            SHARES_FILE: {"rows": shares.height, "sha256": sha256_file(tmp / SHARES_FILE)},
            CLOSE_RAW_FILE: {"rows": close.height, "sha256": sha256_file(tmp / CLOSE_RAW_FILE)},
        },
        "summary": {
            "shares_rows": shares.height,
            "shares_companies": shares["company_id"].n_unique(),
            "close_raw_rows": close.height,
            "close_raw_origins": {r["close_raw_origin"]: r["len"] for r in origins.to_dicts()},
            "shares_available_at_estimated": int(shares["available_at_estimated"].sum()),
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


def read_interim(valuation_dir: Path) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    """``(acciones, close_raw, manifiesto)`` verificando los sha256 del manifiesto."""
    man = json.loads((valuation_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    for name in (SHARES_FILE, CLOSE_RAW_FILE):
        if sha256_file(valuation_dir / name) != man["outputs"][name]["sha256"]:
            raise PackageImportError(f"{name} no coincide con el manifiesto del interim")
    return (
        pl.read_parquet(valuation_dir / SHARES_FILE),
        pl.read_parquet(valuation_dir / CLOSE_RAW_FILE),
        man,
    )
