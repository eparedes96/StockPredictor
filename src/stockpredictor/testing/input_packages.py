"""Paquetes de entrada sintéticos para probar la ingesta y el validador (ADR 0062)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl

from stockpredictor.intake import ingest

D = dt.date


def manifest(profile: str = "P-TECH") -> dict:
    return {
        "contract_version": "1",
        "package_id": "t",
        "as_of": "2026-12-01",
        "market_id": "XMAD",
        "index_id": "ibex35",
        "currency": "EUR",
        "calendar_id": "XMAD",
        "is_test_data": True,
        "tables": {},
        "provenance": {
            "membership_reconstructed": True,
            "available_at_origin": "source",
            "has_verified_close_raw": False,
        },
    }


def membership() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": ["es_a", "es_b"],
            "index_id": ["ibex35", "ibex35"],
            "valid_from": [D(2000, 1, 3), D(2000, 1, 3)],
            "valid_to": [None, D(2010, 6, 30)],
            "source": ["manual", "manual"],
            "announcement_date": [None, None],
            "effective_date": [None, None],
            "is_reconstructed": [None, None],
            "confidence": [None, None],
        },
        schema_overrides={
            "valid_to": pl.Date, "announcement_date": pl.Date, "effective_date": pl.Date,
            "is_reconstructed": pl.Boolean, "confidence": pl.String,
        },
    )  # fmt: skip


def companies() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": ["es_a", "es_b"], "market_id": ["XMAD", "XMAD"],
            "currency": ["EUR", "EUR"], "isin": [None, None], "name": [None, None],
            "listing_date": [None, None], "delisting_date": [None, None],
            "delisting_reason": [None, None], "sector": [None, None],
            "sector_valid_from": [None, None],
        },
        schema_overrides={
            "isin": pl.String, "name": pl.String, "listing_date": pl.Date,
            "delisting_date": pl.Date, "delisting_reason": pl.String, "sector": pl.String,
            "sector_valid_from": pl.Date,
        },
    )  # fmt: skip


def prices() -> pl.DataFrame:
    rows = []
    for cid in ("es_a", "es_b"):
        for i, day in enumerate([D(2024, 1, 2), D(2024, 1, 3), D(2024, 1, 4)]):
            rows.append(
                {
                    "company_id": cid, "date": day, "adj_close": 10.0 + i,
                    "close_split_adjusted": 11.0 + i, "volume": 1000 + i, "close_raw": None,
                    "open": 10.5, "high": 12.0 + i, "low": 9.5, "price_quality": "adj_only",
                    "source": "manual", "snapshot_id": "t", "is_test_data": True,
                }
            )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"close_raw": pl.Float64, "volume": pl.Int64})


def fundamentals(**over: object) -> pl.DataFrame:
    base = {
        "company_id": "es_a", "scope": "consolidated", "period_end": D(2023, 12, 31),
        "period_type": "year", "concept": "revenue", "version": 0, "value": 100.0,
        "value_status": "ok", "currency": "EUR", "available_at": D(2024, 2, 20),
        "available_at_estimated": False, "first_release_value": None, "is_restated": False,
        "is_test_data": True,
    }  # fmt: skip
    base.update(over)
    return pl.DataFrame([base], schema_overrides={"first_release_value": pl.Float64})


def build(
    tmp: Path, tables: dict[str, pl.DataFrame] | None = None, profile: str = "P-TECH"
) -> Path:
    t = {"index_membership": membership(), "companies": companies(), "prices_daily": prices()}
    t.update(tables or {})
    ingest.write_package(tmp, manifest(profile), t, profile)
    return tmp
