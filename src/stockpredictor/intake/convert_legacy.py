"""Convierte datos ya existentes (interim de precios + composición de ``data/reference``) en un
paquete de entrada del contrato (ADR 0062, VI-6).

No inventa nada: solo remapea columnas. Lo que el contrato pide y el dato antiguo no tiene
(``delisting_date``, ``isin``, verificación de ``close_raw``) queda vacío o declarado como no
verificado, y es el validador quien lo etiqueta. El manifiesto registra ``source_interim_hash``
para que la compuerta sepa que el interim deriva de este paquete.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl
import yaml

from stockpredictor.intake import ingest
from stockpredictor.interim import fundamentals

PRICES_FILE = "prices_daily.parquet"
EVENTS_FILE = "price_adjustment_events.parquet"
MANIFEST_FILE = "manifest.json"
MEMBERSHIP_CSV = Path("index_membership") / "{index_id}.csv"


def split_ratio(text: str | None) -> float | None:
    """``"4:1"`` (nuevas:antiguas) → 4.0; ``"1:25"`` → 0.04 (contrato: nuevas por antigua)."""
    if not text or ":" not in text:
        return None
    a, b = text.split(":", 1)
    try:
        num, den = float(a), float(b)
    except ValueError:
        return None
    return num / den if num > 0 and den > 0 else None


def events_to_contract(events: pl.DataFrame) -> pl.DataFrame:
    """Solo splits y dividendos con fecha ex; los saltos derivados (``adj_ratio_step``,
    ``close_jump``) son diagnósticos del interim, no eventos corporativos declarados."""
    ev = events.filter(pl.col("event_kind").is_in(["split", "dividend"]))
    return pl.DataFrame(
        {
            "company_id": ev["company_id"],
            "date": ev["date"],
            "event_kind": ev["event_kind"],
            "ratio": pl.Series(
                [
                    split_ratio(r) if k == "split" else None
                    for r, k in zip(ev["split_ratio"], ev["event_kind"], strict=True)
                ],
                dtype=pl.Float64,
            ),
            "amount": pl.Series(
                [
                    a if k == "dividend" else None
                    for a, k in zip(ev["amount"], ev["event_kind"], strict=True)
                ],
                dtype=pl.Float64,
            ),
        }
    ).unique(["company_id", "date", "event_kind"], keep="first")


def membership_to_contract(raw: pl.DataFrame) -> pl.DataFrame:
    """El CSV de referencia tiene ``valid_to`` exclusivo; el contrato, inclusivo."""
    return pl.DataFrame(
        {
            "company_id": raw["company_id"],
            "index_id": raw["index_id"],
            "valid_from": raw["valid_from"],
            "valid_to": raw["valid_to"] - dt.timedelta(days=1),
            "source": raw["source"],
            "announcement_date": raw["announcement_date"],
            "effective_date": raw["effective_date"],
            "is_reconstructed": pl.Series(
                [c != "high" for c in raw["confidence"]], dtype=pl.Boolean
            ),
            "confidence": raw["confidence"],
        }
    )


FUNDAMENTALS_COLUMNS = (
    "company_id", "scope", "period_start", "period_end", "period_type", "concept", "version",
    "value", "value_status", "currency", "available_at", "available_at_estimated",
    "first_release_value", "is_restated", "is_test_data",
)  # fmt: skip


def _fundamentals_tables(
    fundamentals_dir: Path, company_ids: set[str]
) -> tuple[dict[str, pl.DataFrame], dict[str, Any]]:
    """Interim de fundamentales → ``fundamentals_reported`` del contrato.

    Solo remapea: ``period_start`` real (no derivada), fechas y versiones intactas. Se descartan
    ``issuer_code``, ``fiscal_year``, ``available_at_source``, ``source_filing_id`` y
    ``taxonomy``, que quedan en el manifiesto del interim de origen."""
    fm = json.loads((fundamentals_dir / MANIFEST_FILE).read_text(encoding="utf8"))
    rep = pl.read_parquet(fundamentals_dir / "fundamentals_reported.parquet")
    rep = rep.filter(pl.col("company_id").is_in(sorted(company_ids))).select(FUNDAMENTALS_COLUMNS)
    return {"fundamentals_reported": rep}, fm


def export_legacy_package(
    interim_dir: Path,
    reference_dir: Path,
    market_cfg: Path,
    out_dir: Path,
    index_id: str = "ibex35",
    profile: str = "P-TECH",
    fundamentals_dir: Path | None = None,
) -> dict[str, Any]:
    """Escribe el paquete y devuelve ``{"package_hash", "outputs", "source_interim_hash"}``.

    Con ``fundamentals_dir`` (``data/interim/fundamentals/<hash>``) añade ``fundamentals_reported``
    (solo las empresas de ``companies``) y la marca ``is_financial`` (ADR 0064)."""
    inter = json.loads((interim_dir / MANIFEST_FILE).read_text(encoding="utf8"))
    market = yaml.safe_load(market_cfg.read_text(encoding="utf8"))
    prices = pl.read_parquet(interim_dir / PRICES_FILE)
    events = pl.read_parquet(interim_dir / EVENTS_FILE)
    raw_m = pl.read_csv(
        reference_dir / str(MEMBERSHIP_CSV).format(index_id=index_id),
        schema_overrides={
            "valid_from": pl.Date, "valid_to": pl.Date,
            "announcement_date": pl.Date, "effective_date": pl.Date,
        },
    )  # fmt: skip
    mem = membership_to_contract(raw_m)
    # as_of = última sesión con precio real en los datos (no una fecha fija ni «hoy»). Un evento
    # posterior (p. ej. un dividendo con fecha ex ya anunciada pero sin barra de cierre todavía)
    # no se puede explicar con precios y el contrato lo rechaza: se deja fuera y se declara.
    as_of = prices["date"].max()
    all_events = events_to_contract(events)
    package_events = all_events.filter(pl.col("date") <= as_of)
    events_after_as_of = all_events.height - package_events.height
    ids = sorted(set(mem["company_id"].to_list()) | set(prices["company_id"].unique().to_list()))
    comp = pl.DataFrame(
        {
            "company_id": ids,
            "market_id": [market.get("calendar", "XMAD")] * len(ids),
            "currency": [market["currency"]] * len(ids),
        }
    ).with_columns(
        pl.lit(None, dtype=pl.String).alias("isin"),
        pl.lit(None, dtype=pl.String).alias("name"),
        pl.lit(None, dtype=pl.Date).alias("listing_date"),
        pl.lit(None, dtype=pl.Date).alias("delisting_date"),
        pl.lit(None, dtype=pl.String).alias("delisting_reason"),
        pl.lit(None, dtype=pl.String).alias("sector"),
        pl.lit(None, dtype=pl.Date).alias("sector_valid_from"),
    )
    fund_tables: dict[str, pl.DataFrame] = {}
    fund_manifest: dict[str, Any] = {}
    has_financial_file = (reference_dir / fundamentals.FINANCIAL_FILE).exists()
    financial = fundamentals.load_financial_entities(reference_dir) if has_financial_file else set()
    has_fund: set[str] = set()
    if fundamentals_dir is not None:
        fund_tables, fund_manifest = _fundamentals_tables(fundamentals_dir, set(ids))
        has_fund = set(fund_tables["fundamentals_reported"]["company_id"].unique().to_list())
        profile = profile if profile != "P-TECH" else "P-FUND"
    # True solo si está en financial_entities.csv; False solo si hay cifras que lo respalden
    # (el IPP clasifica al emisor); sin cifras no se afirma nada (nulo).
    comp = comp.with_columns(
        pl.when(pl.col("company_id").is_in(sorted(financial)))
        .then(pl.lit(True))
        .when(pl.col("company_id").is_in(sorted(has_fund)))
        .then(pl.lit(False))
        .otherwise(pl.lit(None, dtype=pl.Boolean))
        .alias("is_financial")
    )
    snap = prices["snapshot_id"].unique().sort().to_list()
    manifest: dict[str, Any] = {
        "contract_version": "1",
        "package_id": f"{index_id}-legacy-{inter['interim_hash']}",
        "as_of": str(as_of),
        "market_id": market.get("calendar", "XMAD"),
        "index_id": index_id,
        "currency": market["currency"],
        "calendar_id": market.get("calendar", "XMAD"),
        "is_test_data": False,
        "source_interim_hash": inter["interim_hash"],
        "tables": {
            t: {"provider": "legacy_interim", "downloaded_at": inter["built_at"][:10]}
            for t in ("index_membership", "companies", "prices_daily", "price_adjustment_events")
        },
        "provenance": {
            "membership_reconstructed": True,
            "available_at_origin": "estimated",
            "has_verified_close_raw": False,
            "price_snapshots": snap,
            "events_after_as_of_dropped": events_after_as_of,
        },
    }
    if fund_tables:
        manifest["source_fundamentals_interim_hash"] = fund_manifest["interim_hash"]
        manifest["tables"]["fundamentals_reported"] = {
            "provider": "legacy_interim_cnmv",
            "downloaded_at": str(fund_manifest["inputs"]["snapshot"]),
        }
        est = fund_tables["fundamentals_reported"]["available_at_estimated"].any()
        manifest["provenance"]["available_at_origin"] = "mixed" if est else "source"
    tables = {
        **fund_tables,
        "index_membership": mem,
        "companies": comp,
        "prices_daily": prices.select(
            "company_id", "date", "adj_close", "close_split_adjusted", "volume", "close_raw",
            "open", "high", "low", "price_quality", "source", "snapshot_id", "is_test_data",
        ),
        "price_adjustment_events": package_events,
    }  # fmt: skip
    res = ingest.write_package(out_dir, manifest, tables, profile)
    return {**res, "source_interim_hash": inter["interim_hash"]}
