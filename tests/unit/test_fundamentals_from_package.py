"""Paquete → interim de fundamentales (ADR 0064, F-3)."""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.interim import fundamentals_from_package as ffp
from stockpredictor.interim.from_package import PackageImportError
from stockpredictor.quality import schemas as sc
from stockpredictor.testing.input_packages import long_fundamentals, long_package

KEY = ["company_id", "scope", "period_end", "period_type", "concept", "version"]
TRACE = ("issuer_code", "fiscal_year", "available_at_source", "source_filing_id", "taxonomy")


def _pkg(tmp: Path, **kw: object) -> Path:
    return long_package(
        tmp, n_companies=12, years=6.0, n_exits=0, profile="P-FUND",
        extra={"fundamentals_reported": long_fundamentals(n_companies=12, years=6.0, **kw)},
    )  # type: ignore[arg-type]  # fmt: skip


def test_import_is_lossless_and_valid(tmp_path: Path) -> None:
    pkg = _pkg(tmp_path / "pkg")
    out = ffp.import_fundamentals(pkg, tmp_path / "fund")
    got = pl.read_parquet(out / ffp.REPORTED_FILE)
    src = pl.read_parquet(pkg / "fundamentals_reported.parquet").drop("period_start_derived")
    assert got.height == src.height
    cols = [c for c in src.columns if c in got.columns]
    assert got.select(cols).sort(KEY).equals(src.select(cols).sort(KEY))  # nada se reescribe
    assert set(got.columns) == set(sc.FUNDAMENTALS_COLUMNS)
    assert got["available_at_source"].unique().to_list() == ["package"]
    sc.validate_fundamentals_reported(
        got, pl.read_parquet(pkg / "prices_daily.parquet")["date"].max()
    )
    m = json.loads((out / "manifest.json").read_text())
    assert (
        m["source_package_hash"] == json.loads((pkg / "manifest.json").read_text())["package_hash"]
    )
    assert m["outputs"][ffp.REPORTED_FILE]["rows"] == got.height and m["interim_hash"] == out.name


def test_hash_is_deterministic_and_follows_the_package(tmp_path: Path) -> None:
    a = ffp.import_fundamentals(_pkg(tmp_path / "a"), tmp_path / "o1")
    b = ffp.import_fundamentals(_pkg(tmp_path / "b"), tmp_path / "o2")
    assert a.name == b.name
    c = ffp.import_fundamentals(_pkg(tmp_path / "c", seed=12), tmp_path / "o3")
    assert c.name != a.name


def test_estimated_dates_keep_their_flag(tmp_path: Path) -> None:
    fund_est = long_fundamentals(n_companies=12, years=6.0, estimated=True)
    pkg = long_package(
        tmp_path / "p", n_companies=12, years=6.0, n_exits=0, profile="P-FUND",
        extra={"fundamentals_reported": fund_est},
        provenance={"membership_reconstructed": False, "available_at_origin": "estimated",
                    "has_verified_close_raw": False},
    )  # fmt: skip
    got = pl.read_parquet(ffp.import_fundamentals(pkg, tmp_path / "o") / ffp.REPORTED_FILE)
    assert got["available_at_estimated"].all()
    assert got["available_at_source"].unique().to_list() == ["estimated_conservative"]


def test_rejects_test_data_and_missing_table(tmp_path: Path) -> None:
    test_pkg = long_package(tmp_path / "t", n_companies=12, years=6.0, is_test_data=True)
    with pytest.raises(PackageImportError, match="prueba"):
        ffp.import_fundamentals(test_pkg, tmp_path / "o")
    no_fund = long_package(tmp_path / "n", n_companies=12, years=6.0, n_exits=0)
    with pytest.raises(PackageImportError, match="fundamentals_reported"):
        ffp.import_fundamentals(no_fund, tmp_path / "o")
