"""Validador L0-L2: un paquete limpio pasa y cada defecto inyectado produce su código (ADR 0062)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.cli import main
from stockpredictor.intake import ingest
from stockpredictor.validation.findings import ERROR, WARNING
from stockpredictor.validation.runner import validate_package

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


def codes(report, severity: str | None = None) -> set[str]:  # type: ignore[no-untyped-def]
    return report.codes(severity)


def test_clean_package_has_no_errors(tmp_path: Path) -> None:
    rep = validate_package(build(tmp_path / "p"))
    assert not rep.errors, rep.render()


def test_clean_fund_package(tmp_path: Path) -> None:
    pkg = build(tmp_path / "p", {"fundamentals_reported": fundamentals()}, "P-FUND")
    assert not validate_package(pkg).errors


# ---- L0
def test_l0_tampered_file_and_manifest(tmp_path: Path) -> None:
    pkg = build(tmp_path / "p")
    prices().head(2).write_parquet(pkg / "prices_daily.parquet")
    assert "PKG_HASH_MISMATCH" in codes(validate_package(pkg), ERROR)
    pkg2 = build(tmp_path / "q")
    m = json.loads((pkg2 / "manifest.json").read_text(encoding="utf8"))
    m["as_of"] = "2020-01-01"
    (pkg2 / "manifest.json").write_text(json.dumps(m), encoding="utf8")
    assert "PKG_PACKAGE_HASH" in codes(validate_package(pkg2), ERROR)


def test_l0_missing_table_and_not_ingested(tmp_path: Path) -> None:
    pkg = build(tmp_path / "p")
    (pkg / "companies.parquet").unlink()
    c = codes(validate_package(pkg), ERROR)
    assert "PKG_FILE_MISSING" in c
    (pkg / "manifest.json").write_text(json.dumps({"contract_version": "1"}), encoding="utf8")
    assert "PKG_NOT_INGESTED" in codes(validate_package(pkg), ERROR)
    assert "PKG_MANIFEST_MISSING" in codes(validate_package(tmp_path / "vacio"), ERROR)


def test_l0_profile_requires_fundamentals(tmp_path: Path) -> None:
    rep = validate_package(build(tmp_path / "p"), profile="P-FUND")
    assert "PKG_TABLE_MISSING" in codes(rep, ERROR)


# ---- L1
@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d.with_columns(pl.lit(-1.0).alias("adj_close")), "SCHEMA_GREATER_THAN"),
        (lambda d: d.with_columns(pl.lit("zzz").alias("price_quality")), "SCHEMA_ISIN"),
        (
            lambda d: d.with_columns(pl.lit(D(2030, 1, 1)).alias("date")),
            "SCHEMA_LESS_THAN_OR_EQUAL_TO",
        ),
        (
            lambda d: d.with_columns(pl.lit(50.0).alias("adj_close")),
            "SCHEMA_ADJ_CLOSE_NOT_ABOVE_CLOSE",
        ),
        (
            lambda d: d.with_columns(pl.lit(-5).cast(pl.Int64).alias("volume")),
            "SCHEMA_GREATER_THAN_OR_EQUAL_TO",
        ),
        (
            lambda d: d.with_columns(
                pl.lit(None, dtype=pl.Float64).alias("adj_close"),
                pl.lit(None, dtype=pl.Float64).alias("close_split_adjusted"),
            ),
            "SCHEMA_ROW_HAS_A_CLOSE",
        ),
    ],
)
def test_l1_price_defects(tmp_path: Path, mutate, expected: str) -> None:  # type: ignore[no-untyped-def]
    rep = validate_package(build(tmp_path / "p", {"prices_daily": mutate(prices())}))
    assert expected in codes(rep, ERROR), rep.render()
    assert not rep.of(level="L2", severity=ERROR)  # L2 no corre sobre tablas con el esquema roto


def test_l1_wrong_dtype_and_extra_column(tmp_path: Path) -> None:
    px = prices().with_columns(pl.col("volume").cast(pl.Float64), pl.lit(1).alias("extra"))
    rep = validate_package(build(tmp_path / "p", {"prices_daily": px}))
    assert rep.of(ERROR, "L1")


def test_l1_fundamentals_rules(tmp_path: Path) -> None:
    def run(**over: object) -> set[str]:
        pkg = build(
            tmp_path / f"p{len(over)}{hash(str(over))}",
            {"fundamentals_reported": fundamentals(**over)},
            "P-FUND",
        )
        return codes(validate_package(pkg), ERROR)

    assert "SCHEMA_AVAILABLE_AT_NOT_BEFORE_PERIOD_END" in run(available_at=D(2023, 6, 30))
    assert "SCHEMA_LESS_THAN_OR_EQUAL_TO" in run(available_at=D(2027, 1, 1))
    assert "SCHEMA_VALUE_MATCHES_VALUE_STATUS" in run(value=None)
    assert "SCHEMA_VALUE_MATCHES_VALUE_STATUS" in run(value_status="not_reported")
    assert "SCHEMA_ISIN" in run(concept="ebitda")


def test_l1_events_shares_index_level_fx(tmp_path: Path) -> None:
    ev = pl.DataFrame(
        {"company_id": ["es_a"], "date": [D(2024, 1, 3)], "event_kind": ["split"],
         "ratio": [None], "amount": [None]},
        schema_overrides={"ratio": pl.Float64, "amount": pl.Float64},
    )  # fmt: skip
    rep = validate_package(build(tmp_path / "p", {"price_adjustment_events": ev}))
    assert "SCHEMA_SPLIT_HAS_RATIO" in codes(rep, ERROR)


# ---- L2
def test_l2_duplicate_key(tmp_path: Path) -> None:
    rep = validate_package(
        build(tmp_path / "p", {"prices_daily": pl.concat([prices(), prices().head(1)])})
    )
    assert "DUPLICATE_KEY" in codes(rep, ERROR)


def test_l2_membership_overlap_other_index_and_no_exits(tmp_path: Path) -> None:
    m = pl.concat(
        [membership(), membership().head(1).with_columns(pl.lit(D(2005, 1, 1)).alias("valid_from"))]
    )
    assert "MEMBERSHIP_OVERLAP" in codes(
        validate_package(build(tmp_path / "p", {"index_membership": m})), ERROR
    )
    other = membership().with_columns(pl.lit("nasdaq100").alias("index_id"))
    assert "MEMBERSHIP_OTHER_INDEX" in codes(
        validate_package(build(tmp_path / "q", {"index_membership": other})), ERROR
    )
    nex = membership().with_columns(pl.lit(None, dtype=pl.Date).alias("valid_to"))
    assert "MEMBERSHIP_NO_EXITS" in codes(
        validate_package(build(tmp_path / "r", {"index_membership": nex})), WARNING
    )
    inverted = membership().with_columns(pl.lit(D(1999, 1, 1)).alias("valid_to"))
    assert "SCHEMA_VALID_TO_NOT_BEFORE_VALID_FROM" in codes(
        validate_package(build(tmp_path / "s", {"index_membership": inverted})), ERROR
    )


def test_l2_company_market_currency_ticker(tmp_path: Path) -> None:
    c = companies().with_columns(pl.col("currency").str.replace("EUR", "USD"))
    assert "COMPANY_OTHER_CURRENCY" in codes(
        validate_package(build(tmp_path / "p", {"companies": c})), ERROR
    )
    t = companies().with_columns(pl.Series("company_id", ["SAN", "BBVA"]))
    assert "COMPANY_ID_LOOKS_LIKE_TICKER" in codes(
        validate_package(build(tmp_path / "q", {"companies": t})), WARNING
    )


def test_l2_fundamentals_versions(tmp_path: Path) -> None:
    gap = pl.concat(
        [fundamentals(), fundamentals(version=2, available_at=D(2024, 9, 1), is_restated=True)]
    )
    rep = validate_package(build(tmp_path / "p", {"fundamentals_reported": gap}, "P-FUND"))
    assert "FUNDAMENTALS_VERSION_GAP" in codes(rep, ERROR)
    early = pl.concat(
        [fundamentals(), fundamentals(version=1, available_at=D(2024, 1, 5), is_restated=True)]
    )
    rep = validate_package(build(tmp_path / "q", {"fundamentals_reported": early}, "P-FUND"))
    assert "FUNDAMENTALS_VERSION_DATE_ORDER" in codes(
        rep, ERROR
    ) or "SCHEMA_AVAILABLE_AT_NOT_BEFORE_PERIOD_END" in codes(rep, ERROR)
    good = pl.concat(
        [
            fundamentals(),
            fundamentals(
                version=1,
                available_at=D(2024, 9, 1),
                is_restated=True,
                value=110.0,
                first_release_value=100.0,
            ),
        ]
    )
    assert not validate_package(
        build(tmp_path / "r", {"fundamentals_reported": good}, "P-FUND")
    ).errors
    bad_first = pl.concat(
        [
            fundamentals(),
            fundamentals(
                version=1,
                available_at=D(2024, 9, 1),
                is_restated=True,
                value=110.0,
                first_release_value=7.0,
            ),
        ]
    )
    assert "FUNDAMENTALS_FIRST_RELEASE_MISMATCH" in codes(
        validate_package(build(tmp_path / "t", {"fundamentals_reported": bad_first}, "P-FUND")),
        WARNING,
    )


def test_l2_price_warnings(tmp_path: Path) -> None:
    px = prices().with_columns(pl.lit(1.0).alias("high"), pl.lit(5.0).alias("low"))
    rep = validate_package(build(tmp_path / "p", {"prices_daily": px}))
    assert "SCHEMA_HIGH_NOT_BELOW_LOW" in codes(rep, WARNING)
    assert not rep.errors


def test_cli_validate_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pkg = build(tmp_path / "ok")
    assert main(["validate-input", "--package", str(pkg)]) == 0
    bad = build(
        tmp_path / "bad", {"prices_daily": prices().with_columns(pl.lit(-1.0).alias("adj_close"))}
    )
    assert main(["validate-input", "--package", str(bad)]) == 2
    out = capsys.readouterr().out
    assert "SCHEMA_GREATER_THAN" in out and "prices_daily" in out


def test_csv_package_ingest_then_validate(tmp_path: Path) -> None:
    pkg = tmp_path / "in"
    pkg.mkdir()
    (pkg / "manifest.json").write_text(
        json.dumps(
            {
                **manifest(),
                "tables": dict.fromkeys(
                    ("index_membership", "companies", "prices_daily"),
                    {"provider": "manual", "downloaded_at": "2026-12-01"},
                ),
            }
        ),
        encoding="utf8",
    )
    (pkg / "index_membership.csv").write_text(
        "company_id,index_id,valid_from,valid_to,source\n"
        "es_a,ibex35,2000-01-03,,manual\nes_b,ibex35,2000-01-03,2010-06-30,manual\n",
        encoding="utf8",
    )
    (pkg / "companies.csv").write_text(
        "company_id,market_id,currency\nes_a,XMAD,EUR\nes_b,XMAD,EUR\n", encoding="utf8"
    )
    (pkg / "prices_daily.csv").write_text(
        "company_id,date,adj_close,close_split_adjusted,volume\nes_a,2024-01-02,10.5,11.0,1000\n",
        encoding="utf8",
    )
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")
    assert res["ok"], [i.render() for i in res["issues"]]
    rep = validate_package(tmp_path / "out")
    assert not rep.errors, rep.render()
