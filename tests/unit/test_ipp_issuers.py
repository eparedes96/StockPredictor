"""Contrato de data/reference/ipp_issuers.csv (CO-0): emisores del IPP y cobertura de precios."""

from __future__ import annotations

from pathlib import Path

import polars as pl

CSV = Path(__file__).resolve().parents[2] / "data" / "reference" / "ipp_issuers.csv"
CATEGORIES = {"equity_candidate", "non_equity_vehicle"}
PRICE_FLAGS = {"", "yes", "no_rows_at_anchors", "ambiguous_slug", "slug_not_found"}


def _load() -> pl.DataFrame:
    return pl.read_csv(CSV, infer_schema_length=0).with_columns(pl.col(pl.String).fill_null(""))


def test_columns_and_categories() -> None:
    df = _load()
    assert {"issuer_id", "ipp_taxonomy", "ipp_name", "category", "source", "source_date"} <= set(
        df.columns
    )
    assert set(df["category"]) <= CATEGORIES
    assert set(df["bolsamania_prices"]) <= PRICE_FLAGS


def test_key_is_unique_per_taxonomy() -> None:
    df = _load()
    assert df.select(["issuer_id", "ipp_taxonomy", "ipp_name"]).is_duplicated().sum() == 0


def test_vehicles_have_no_price_claims() -> None:
    df = _load().filter(pl.col("category") == "non_equity_vehicle")
    assert (df["yahoo_symbol"] == "").all()
    assert (df["bolsamania_prices"] == "").all()


def test_yes_requires_slug_and_anchor() -> None:
    df = _load().filter(pl.col("bolsamania_prices") == "yes")
    assert (df["bolsamania_slug"] != "").all()
    assert (df["bolsamania_first_anchor"] != "").all()
    assert (df["yahoo_symbol"] == "").all()
