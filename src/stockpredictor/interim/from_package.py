"""Paquete de entrada → interim de precios (ADR 0063).

Es el camino de la carga manual: el paquete (ya ingerido, con hashes) se convierte en la misma capa
``interim`` que producen los extractores, más los intervalos de membresía. A partir de aquí
``build-dataset``, ``train-eval`` y ``predict-baselines`` no distinguen el origen. No se extrae
nada: la derivación de eventos y la clasificación de saltos reutilizan ``interim.prices``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.interim import prices as ip
from stockpredictor.quality import schemas as sc
from stockpredictor.universe.membership import INTERVAL_COLUMNS
from stockpredictor.validation import package as pk

ADAPTER_VERSION = "vi8.1"
MEMBERSHIP_FILE = "membership_intervals.parquet"
PACKAGE_SOURCE = "package"


class PackageImportError(RuntimeError):
    """El paquete no puede convertirse en interim."""


def ratio_text(ratio: float | None) -> str | None:
    """Factor del split (nuevas por antigua) → ``"nuevas:antiguas"``: 4.0 es 4:1, 0.04 es 1:25."""
    if ratio is None or ratio <= 0:
        return None
    f = Fraction(ratio).limit_denominator(1000)
    return f"{f.numerator}:{f.denominator}"


def prices_from_package(px: pl.DataFrame) -> pl.DataFrame:
    """Columnas del contrato interim; ``source`` pasa a ``package`` (el proveedor queda en el
    manifiesto del paquete)."""
    return (
        px.with_columns(pl.lit(PACKAGE_SOURCE).alias("source"))
        .select(list(sc.PRICES_DAILY_COLUMNS))
        .sort("company_id", "date")
    )


def declared_from_package(ev: pl.DataFrame | None, snapshot_id: str) -> pl.DataFrame:
    """Splits y dividendos declarados en el formato que espera ``derive_events``."""
    schema = {
        "company_id": pl.String,
        "date": pl.Date,
        "event_type": pl.String,
        "amount": pl.Float64,
        "split_ratio": pl.String,
        "snapshot_id": pl.String,
    }
    if ev is None or ev.height == 0:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame(
        {
            "company_id": ev["company_id"],
            "date": ev["date"],
            "event_type": ev["event_kind"],
            "amount": ev["amount"],
            "split_ratio": pl.Series(
                [
                    ratio_text(r) if k == "split" else None
                    for r, k in zip(ev["ratio"], ev["event_kind"], strict=True)
                ],
                dtype=pl.String,
            ),
            "snapshot_id": pl.Series([snapshot_id] * ev.height, dtype=pl.String),
        },
        schema=schema,
    )


def intervals_from_package(mem: pl.DataFrame, as_of: dt.date) -> pl.DataFrame:
    """Membresía del paquete (``valid_to`` inclusivo) → intervalos ``[valid_from, valid_to)``."""
    n = mem.height
    conf = (
        mem["confidence"].fill_null("medium")
        if "confidence" in mem.columns
        else pl.Series(["medium"] * n)
    )
    ann = (
        mem["announcement_date"]
        if "announcement_date" in mem.columns
        else pl.Series([None] * n, dtype=pl.Date)
    )
    eff = mem["effective_date"] if "effective_date" in mem.columns else mem["valid_from"]
    return (
        pl.DataFrame(
            {
                "company_id": mem["company_id"],
                "index_id": mem["index_id"],
                "valid_from": mem["valid_from"],
                "valid_to": mem["valid_to"] + dt.timedelta(days=1),
                "announcement_date": ann,
                "effective_date": eff.fill_null(mem["valid_from"]),
                "revision_id": pl.Series(range(n), dtype=pl.Int32),
                "exit_revision_id": pl.Series([None] * n, dtype=pl.Int32),
                "source": mem["source"],
                "source_ref": pl.Series(["package"] * n),
                "source_date": pl.Series([as_of] * n, dtype=pl.Date),
                "confidence": conf,
                "reviewed": pl.Series([False] * n),
                "notes": pl.Series([""] * n),
            }
        )
        .sort("valid_from", "company_id")
        .select(INTERVAL_COLUMNS)
    )


def interim_hash(package_hash: str, params: ip.InterimParams) -> str:
    blob = json.dumps(
        {
            "adapter_version": ADAPTER_VERSION,
            "code_version": ip.CODE_VERSION,
            "schema_version": sc.SCHEMA_VERSION,
            "params": asdict(params),
            "package_hash": package_hash,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def import_package(
    package_dir: Path, out_dir: Path, params: ip.InterimParams | None = None
) -> Path:
    """Construye ``<out_dir>/<hash>/`` (atómico) y devuelve su ruta.

    Rechaza paquetes con errores de L0 (hashes, versión, tablas), de prueba (regla 9) o sin
    las tablas del perfil mínimo. La aptitud para entrenar o inferir la decide ``validate-input``
    y la compuerta de ``build-dataset``, no este adaptador.
    """
    params = params or ip.InterimParams()
    manifest, tables, as_of, _prof, l0 = pk.load_package(package_dir)
    errors = [f.render() for f in l0 if f.severity == "error"]
    if manifest is None or errors or as_of is None:
        raise PackageImportError(
            "paquete inválido (L0): " + "; ".join(errors or ["sin manifiesto"])
        )
    if manifest.get("is_test_data"):
        raise PackageImportError("paquete de prueba (is_test_data): no entra en datos reales")
    for need in ("prices_daily", "index_membership"):
        if need not in tables:
            raise PackageImportError(f"falta la tabla {need}")
    snapshot = str(manifest["package_id"])
    prices = prices_from_package(tables["prices_daily"])
    declared = declared_from_package(tables.get("price_adjustment_events"), snapshot)
    events = ip.derive_events(
        prices, declared, ip.load_review(package_dir), params, "package_event"
    )
    sc.validate_prices_daily(prices, as_of)
    sc.validate_price_adjustment_events(events, as_of)
    intervals = intervals_from_package(tables["index_membership"], as_of)
    h = interim_hash(str(manifest["package_hash"]), params)
    final = out_dir / h
    tmp = out_dir / f".{h}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    prices.write_parquet(tmp / ip.PRICES_FILE)
    events.write_parquet(tmp / ip.EVENTS_FILE)
    intervals.write_parquet(tmp / MEMBERSHIP_FILE)
    out_manifest: dict[str, Any] = {
        "interim_hash": h,
        "code_version": ip.CODE_VERSION,
        "adapter_version": ADAPTER_VERSION,
        "schema_version": sc.SCHEMA_VERSION,
        "params": asdict(params),
        "inputs": [
            {
                "provider": PACKAGE_SOURCE,
                "snapshot_id": snapshot,
                "package_hash": manifest["package_hash"],
            }
        ],
        "source_package_hash": manifest["package_hash"],
        "universe": {
            "index_id": manifest["index_id"],
            "market_id": manifest["market_id"],
            "currency": manifest["currency"],
            "prices_from": str(prices["date"].min()),
            "as_of": str(as_of),
        },
        "outputs": {
            ip.PRICES_FILE: {"rows": prices.height, "sha256": sha256_file(tmp / ip.PRICES_FILE)},
            ip.EVENTS_FILE: {"rows": events.height, "sha256": sha256_file(tmp / ip.EVENTS_FILE)},
            MEMBERSHIP_FILE: {
                "rows": intervals.height,
                "sha256": sha256_file(tmp / MEMBERSHIP_FILE),
            },
        },
        "summary": ip.quality_summary(prices, events, {}),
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
