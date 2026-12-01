"""Contrato P-VAL (ADR 0065): columnas nuevas, dominios, procedencia y configuración."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import yaml

from stockpredictor.intake import templates
from stockpredictor.quality import input_schemas as isc
from stockpredictor.quality import input_spec as sp
from stockpredictor.testing.input_packages import (
    build,
    shares_row,
    verification_row,
)
from stockpredictor.validation.findings import ERROR
from stockpredictor.validation.runner import validate_package

AS_OF = dt.date(2026, 12, 1)
CONFIG = Path(__file__).resolve().parents[2] / "configs"


def _errors(table: str, df: pl.DataFrame) -> set[str]:
    errors, _ = isc.contract_failures(table, df, AS_OF)
    return set(errors["check"].to_list()) if errors.height else set()


def test_valid_rows_pass() -> None:
    assert not _errors("shares_outstanding", shares_row())
    assert not _errors("verification_points", verification_row())


@pytest.mark.parametrize(
    ("over", "check"),
    [
        ({"as_of_date": dt.date(2024, 3, 1)}, "as_of_date_not_after_available_at"),
        ({"nominal_value": None}, "capital_over_nominal_has_inputs"),
        ({"shares_source": "otro"}, "isin"),
        ({"shares": 0.0}, "greater_than"),
    ],
)
def test_shares_contract_rejects(over: dict[str, Any], check: str) -> None:
    errs = _errors("shares_outstanding", shares_row(**over))
    assert any(check in e for e in errs), errs


def test_shares_dates_cannot_be_after_as_of() -> None:
    assert _errors("shares_outstanding", shares_row(available_at=dt.date(2027, 1, 1)))


def test_verification_kinds_and_source_ref() -> None:
    assert not _errors("verification_points", verification_row(kind="shares", value=1e6))
    assert not _errors("verification_points", verification_row(kind="market_cap", value=1e9))
    missing_ref = verification_row(kind="shares", value=1e6, source_ref=None)
    assert any("source_ref" in e for e in _errors("verification_points", missing_ref))
    no_value = verification_row(kind="market_cap", value=None)
    assert any("value" in e for e in _errors("verification_points", no_value))
    assert _errors("verification_points", verification_row(kind="otro"))


def test_close_raw_origin_requires_close_raw() -> None:
    from stockpredictor.testing.input_packages import prices

    px = prices().with_columns(
        pl.lit(None, dtype=pl.String).alias("close_raw_origin"),
    )
    assert not _errors("prices_daily", px)
    bad = px.with_columns(pl.lit("observed").alias("close_raw_origin"))
    assert any("close_raw_origin_requires_close_raw" in e for e in _errors("prices_daily", bad))
    worse = bad.with_columns(
        pl.lit(10.0).alias("close_raw"), pl.lit("raro").alias("close_raw_origin")
    )
    assert any("isin" in e for e in _errors("prices_daily", worse))


def test_p_val_profile_needs_verification_and_shares() -> None:
    assert set(sp.PROFILE_TABLES["P-VAL"]) >= {"shares_outstanding", "verification_points"}
    assert set(sp.PROFILE_TABLES["P-FUND"]).isdisjoint({"shares_outstanding"})


def test_p_val_template_declares_new_provenance(tmp_path: Path) -> None:
    m = templates.manifest_template("P-VAL")
    assert set(sp.PROVENANCE_VAL_REQUIRED) <= set(m["provenance"])
    assert set(sp.PROVENANCE_VAL_REQUIRED).isdisjoint(
        templates.manifest_template("P-FUND")["provenance"]
    )


def test_p_val_package_requires_provenance_and_valid_origin(tmp_path: Path) -> None:
    tables = {"shares_outstanding": shares_row(), "verification_points": verification_row()}
    pkg = build(tmp_path / "p", tables, "P-VAL")
    rep = validate_package(pkg, "P-VAL", run_probe=False)
    msgs = [f.message for f in rep.findings if f.code == "PKG_PROVENANCE" and f.severity == ERROR]
    assert any("close_raw_origin_mix" in m for m in msgs)
    assert any("shares_origin" in m for m in msgs)
    # un origen fuera de dominio también es error
    m = json.loads((pkg / "manifest.json").read_text(encoding="utf8"))
    m["provenance"]["close_raw_origin_mix"] = "raro"
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf8")
    rep = validate_package(pkg, "P-VAL", run_probe=False)
    assert any("raro" in f.message for f in rep.findings if f.code == "PKG_PROVENANCE")


def test_valuation_config_is_consistent_with_input_profiles() -> None:
    cfg = yaml.safe_load((CONFIG / "valuation.yaml").read_text(encoding="utf8"))
    th = sp.load_thresholds()
    assert cfg["models_enabled"] is False
    assert cfg["shares"]["max_staleness_days"] == th["max_shares_staleness_days"]
    assert cfg["dividend"]["window_days"] == 365
    fin = [k for k, v in cfg["features"].items() if not v["financial"]]
    assert fin == ["price_to_sales"]
    pre = yaml.safe_load((CONFIG / "preregistered.yaml").read_text(encoding="utf8"))
    assert pre["phase2_signal"]["fundamentals"]["valuation_features"] == "disabled"
