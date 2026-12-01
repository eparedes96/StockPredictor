"""``period_start`` derivada y marca ``is_financial`` del contrato de entrada (ADR 0064, F-1)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.intake import ingest
from stockpredictor.testing.input_packages import build, companies, fundamentals
from stockpredictor.validation.findings import ERROR, WARNING
from stockpredictor.validation.runner import validate_package

D = dt.date


def _fund(**over: object) -> pl.DataFrame:
    return fundamentals(is_test_data=True, **over)


@pytest.mark.parametrize(
    ("period_end", "period_type", "expected"),
    [
        (D(2008, 6, 30), "half_year", D(2008, 1, 1)),
        (D(2008, 12, 31), "half_year", D(2008, 7, 1)),
        (D(2008, 12, 31), "year", D(2008, 1, 1)),
        (D(2008, 2, 29), "half_year", D(2007, 9, 1)),
        (D(2024, 3, 31), "year", D(2023, 4, 1)),
    ],
)
def test_period_start_is_derived_and_flagged(
    period_end: dt.date, period_type: str, expected: dt.date
) -> None:
    out = ingest.derive_period_start(_fund(period_end=period_end, period_type=period_type))
    assert out["period_start"][0] == expected and out["period_start_derived"][0] is True


def test_provided_period_start_is_kept_and_not_flagged() -> None:
    df = _fund(period_end=D(2023, 12, 31), period_start=D(2023, 1, 1))
    out = ingest.derive_period_start(df)
    assert out["period_start"][0] == D(2023, 1, 1) and out["period_start_derived"][0] is False


def test_derivation_never_touches_available_at_or_values() -> None:
    """Anti-fuga: derivar el inicio del periodo no mueve ninguna fecha de disponibilidad."""
    df = pl.concat([_fund(period_end=D(2020 + i, 12, 31), value=float(i)) for i in range(4)])
    out = ingest.derive_period_start(df)
    for c in ("available_at", "period_end", "value", "version"):
        assert out[c].to_list() == df[c].to_list()


def test_package_with_derived_period_start_is_clean(tmp_path: Path) -> None:
    pkg = build(tmp_path / "p", {"fundamentals_reported": _fund()}, "P-FUND")
    rep = validate_package(pkg)
    assert not rep.errors, rep.render()
    stored = pl.read_parquet(pkg / "fundamentals_reported.parquet")
    assert stored["period_start"][0] == D(2023, 1, 1) and stored["period_start_derived"][0]


def test_period_start_not_before_end_is_an_error(tmp_path: Path) -> None:
    bad = _fund(period_start=D(2023, 12, 31))
    rep = validate_package(build(tmp_path / "p", {"fundamentals_reported": bad}, "P-FUND"))
    assert "SCHEMA_PERIOD_START_BEFORE_PERIOD_END" in rep.codes(ERROR)


def test_unusual_duration_is_only_a_warning(tmp_path: Path) -> None:
    short = _fund(period_start=D(2023, 4, 1))  # ejercicio de 9 meses declarado como `year`
    rep = validate_package(build(tmp_path / "p", {"fundamentals_reported": short}, "P-FUND"))
    assert not rep.errors, rep.render()
    assert "SCHEMA_PERIOD_DURATION_USUAL" in rep.codes(WARNING)


def test_financial_flag_required_with_fundamentals(tmp_path: Path) -> None:
    comp = companies().with_columns(pl.lit(None, dtype=pl.Boolean).alias("is_financial"))
    pkg = build(tmp_path / "p", {"companies": comp, "fundamentals_reported": _fund()}, "P-FUND")
    assert "FINANCIAL_FLAG_MISSING" in validate_package(pkg).codes(ERROR)
    no_fund = build(tmp_path / "q", {"companies": comp})  # P-TECH: la marca es opcional
    assert "FINANCIAL_FLAG_MISSING" not in validate_package(no_fund).codes()


def test_non_financial_with_not_applicable_is_flagged(tmp_path: Path) -> None:
    na = _fund(value=None, value_status="not_applicable").with_columns(
        pl.col("value").cast(pl.Float64)
    )
    pkg = build(tmp_path / "p", {"fundamentals_reported": na}, "P-FUND")  # es_a: is_financial=false
    assert "FINANCIAL_FLAG_INCOHERENT" in validate_package(pkg).codes(WARNING)
    comp = companies().with_columns(pl.col("is_financial") | (pl.col("company_id") == "es_a"))
    ok = build(tmp_path / "q", {"companies": comp, "fundamentals_reported": na}, "P-FUND")
    assert "FINANCIAL_FLAG_INCOHERENT" not in validate_package(ok).codes()
