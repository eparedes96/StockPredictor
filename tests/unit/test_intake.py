"""Plantillas e ingesta de paquetes de entrada: errores humanos y determinismo (ADR 0062)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.cli import main
from stockpredictor.intake import ingest, templates
from stockpredictor.quality import input_spec as sp


def _manifest(profile: str = "P-TECH") -> dict:
    return {
        "contract_version": "1",
        "package_id": "test_pkg",
        "as_of": "2026-12-01",
        "market_id": "XMAD",
        "index_id": "ibex35",
        "currency": "EUR",
        "calendar_id": "XMAD",
        "is_test_data": True,
        "tables": {
            "index_membership": {"provider": "manual", "downloaded_at": "2026-12-01"},
            "companies": {"provider": "manual", "downloaded_at": "2026-12-01"},
            "prices_daily": {"provider": "manual", "downloaded_at": "2026-12-01"},
        },
        "provenance": {
            "membership_reconstructed": True,
            "available_at_origin": "source",
            "has_verified_close_raw": False,
        },
    }


def _write_package(d: Path, prices: str | None = None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(_manifest()), encoding="utf8")
    (d / "index_membership.csv").write_text(
        "company_id,index_id,valid_from,valid_to,source\n"
        "es_a,ibex35,2000-01-03,,manual\nes_b,ibex35,2000-01-03,2010-06-30,manual\n",
        encoding="utf8",
    )
    (d / "companies.csv").write_text(
        "company_id,market_id,currency\nes_a,XMAD,EUR\nes_b,XMAD,EUR\n", encoding="utf8"
    )
    (d / "prices_daily.csv").write_text(
        prices
        or "company_id,date,adj_close,close_split_adjusted,volume\n"
        "es_a,2024-01-02,10.5,11.0,1000\nes_a,2024-01-03,10.6,11.1,\n",
        encoding="utf8",
    )
    return d


def _codes(result: dict) -> set[str]:
    return {i.code for i in result["issues"]}


def test_valid_package_roundtrip_and_derived_columns(tmp_path: Path) -> None:
    res = ingest.ingest_package(_write_package(tmp_path / "in"), tmp_path / "out", "P-TECH")
    assert res["ok"], [i.render() for i in res["issues"]]
    px = pl.read_parquet(tmp_path / "out" / "prices_daily.parquet")
    assert px.schema["date"] == pl.Date and px.schema["volume"] == pl.Int64
    assert set(px["price_quality"]) == {"adj_only"}
    assert set(px["source"]) == {"manual"} and set(px["snapshot_id"]) == {"test_pkg"}
    assert px["is_test_data"].all()
    assert px["volume"].null_count() == 1  # vacío = ausente, no cero
    mem = pl.read_parquet(tmp_path / "out" / "index_membership.parquet")
    assert mem.filter(pl.col("company_id") == "es_a")["valid_to"][0] is None
    assert (tmp_path / "out" / "ingest_report.md").exists()


def test_ingest_is_deterministic(tmp_path: Path) -> None:
    pkg = _write_package(tmp_path / "in")
    a = ingest.ingest_package(pkg, tmp_path / "o1", "P-TECH")
    b = ingest.ingest_package(pkg, tmp_path / "o2", "P-TECH")
    assert a["package_hash"] == b["package_hash"]
    for t in a["outputs"]:
        assert (tmp_path / "o1" / f"{t}.parquet").read_bytes() == (
            tmp_path / "o2" / f"{t}.parquet"
        ).read_bytes()


def test_parts_are_concatenated(tmp_path: Path) -> None:
    pkg = _write_package(tmp_path / "in")
    (pkg / "prices_daily.csv").rename(pkg / "prices_daily_part_01.csv")
    (pkg / "prices_daily_part_02.csv").write_text(
        "company_id,date,adj_close,close_split_adjusted,volume\nes_b,2024-01-02,3.0,3.1,50\n",
        encoding="utf8",
    )
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")
    assert res["ok"] and res["outputs"]["prices_daily"]["rows"] == 3


@pytest.mark.parametrize(
    ("bad_row", "code"),
    [
        ("es_a,31/01/2024,10.5,11.0,1000\n", "DATE_FORMAT"),
        ("es_a,2024-02-31,10.5,11.0,1000\n", "DATE_INVALID"),
        ("es_a,2024-01-02,10,5,11.0,1000\n", "FILE_READ"),
        ('es_a,2024-01-02,"10,5",11.0,1000\n', "DECIMAL_COMMA"),
        ("es_a,2024-01-02,10.5,11.0,1000.5\n", "NUMBER_INVALID"),
        ("es_a,2024-01-02,N/A,11.0,1000\n", "NUMBER_INVALID"),
        (",2024-01-02,10.5,11.0,1000\n", "NULL_NOT_ALLOWED"),
    ],
)
def test_human_errors_are_reported_with_row_and_fix(
    tmp_path: Path, bad_row: str, code: str
) -> None:
    head = "company_id,date,adj_close,close_split_adjusted,volume\n"
    res = ingest.ingest_package(
        _write_package(tmp_path / "in", head + "es_a,2024-01-02,10.5,11.0,1000\n" + bad_row),
        tmp_path / "out",
        "P-TECH",
    )
    assert not res["ok"]
    assert code in _codes(res)
    issue = next(i for i in res["issues"] if i.code == code)
    if code != "FILE_READ":
        assert issue.examples and issue.examples[0][0] == 3  # fila 3 del fichero
    assert issue.fix
    assert not (tmp_path / "out" / "prices_daily.parquet").exists()  # nada a medias


def test_unknown_column_gets_suggestion_and_missing_required(tmp_path: Path) -> None:
    res = ingest.ingest_package(
        _write_package(
            tmp_path / "in",
            "company_id,date,adjclose,close_split_adjusted,volume\nes_a,2024-01-02,1,1,1\n",
        ),
        tmp_path / "out",
        "P-TECH",
    )
    unknown = next(i for i in res["issues"] if i.code == "COLUMN_UNKNOWN")
    assert "adj_close" in unknown.fix
    assert "COLUMN_MISSING" in _codes(res)


def test_semicolon_delimiter_is_detected_and_accepted_with_flag(tmp_path: Path) -> None:
    csv = "company_id;date;adj_close;close_split_adjusted;volume\nes_a;2024-01-02;10.5;11.0;1\n"
    pkg = _write_package(tmp_path / "in", csv)
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")
    assert "DELIMITER" in _codes(res)
    for f in ("index_membership", "companies"):
        p = pkg / f"{f}.csv"
        p.write_text(p.read_text(encoding="utf8").replace(",", ";"), encoding="utf8")
    res2 = ingest.ingest_package(pkg, tmp_path / "out2", "P-TECH", delimiter=";")
    assert res2["ok"]


def test_manifest_problems(tmp_path: Path) -> None:
    pkg = _write_package(tmp_path / "in")
    m = _manifest()
    m["as_of"] = "REEMPLAZAR: AAAA-MM-DD"
    m["provenance"].pop("membership_reconstructed")
    m["tables"]["prices_daily"] = {"provider": ""}
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf8")
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")
    assert {"MANIFEST_FIELD", "PROVENANCE_MISSING", "TABLE_UNDECLARED"} <= _codes(res)
    assert not res["ok"]


def test_missing_manifest_and_missing_table(tmp_path: Path) -> None:
    empty = tmp_path / "in"
    empty.mkdir()
    assert "MANIFEST_MISSING" in _codes(ingest.ingest_package(empty, tmp_path / "o", "P-TECH"))
    pkg = _write_package(tmp_path / "in2")
    (pkg / "companies.csv").unlink()
    assert "TABLE_MISSING" in _codes(ingest.ingest_package(pkg, tmp_path / "o2", "P-TECH"))


def test_fundamentals_without_available_at_is_rejected(tmp_path: Path) -> None:
    pkg = _write_package(tmp_path / "in")
    m = _manifest("P-FUND")
    m["tables"]["fundamentals_reported"] = {"provider": "manual", "downloaded_at": "2026-12-01"}
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf8")
    cols = [c.name for c in templates.user_columns(sp.TABLES["fundamentals_reported"])]
    row = dict.fromkeys(cols, "")
    row.update(
        company_id="es_a", scope="consolidated", period_end="2023-12-31", period_type="year",
        concept="revenue", version="0", value="100", value_status="ok", currency="EUR",
        available_at_estimated="false",
    )  # fmt: skip
    (pkg / "fundamentals_reported.csv").write_text(
        ",".join(cols) + "\n" + ",".join(row[c] for c in cols) + "\n", encoding="utf8"
    )
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-FUND")
    assert "AVAILABLE_AT_MISSING" in _codes(res) and not res["ok"]


def test_verified_close_raw_declaration_sets_quality(tmp_path: Path) -> None:
    pkg = _write_package(
        tmp_path / "in",
        "company_id,date,adj_close,close_split_adjusted,close_raw,volume\n"
        "es_a,2024-01-02,10.5,11.0,11.2,5\n",
    )
    m = _manifest()
    m["provenance"]["has_verified_close_raw"] = True
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf8")
    assert ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")["ok"]
    assert pl.read_parquet(tmp_path / "out" / "prices_daily.parquet")["price_quality"][0] == (
        "raw_verified"
    )


def test_parquet_input_is_accepted(tmp_path: Path) -> None:
    pkg = _write_package(tmp_path / "in")
    (pkg / "prices_daily.csv").unlink()
    pl.DataFrame(
        {
            "company_id": ["es_a"],
            "date": [dt.date(2024, 1, 2)],
            "adj_close": [10.5],
            "close_split_adjusted": [11.0],
            "volume": [7],
        }
    ).write_parquet(pkg / "prices_daily.parquet")
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")
    assert res["ok"], [i.render() for i in res["issues"]]


def test_template_then_cli_ingest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    t = tmp_path / "plantilla"
    assert main(["init-input-template", "--profile", "P-FUND", "--out", str(t)]) == 0
    assert main(["init-input-template", "--profile", "P-FUND", "--out", str(t)]) == 2  # no pisa
    assert (t / "LEEME.md").exists() and (t / "schema.json").exists()
    schema = json.loads((t / "schema.json").read_text(encoding="utf8"))
    assert "fundamentals_reported" in schema["tables"]
    header = (t / "prices_daily.csv").read_text(encoding="utf8").strip()
    assert "price_quality" not in header and "adj_close" in header  # derivadas fuera
    # la plantilla sin rellenar se rechaza con el manifiesto sin rellenar
    out = tmp_path / "o"
    assert main(["ingest-input", "--input", str(t), "--out", str(out), "--profile", "P-FUND"]) == 2
    assert "MANIFEST_FIELD" in capsys.readouterr().out


def test_guide_example_rows_ingest_cleanly(tmp_path: Path) -> None:
    """Las filas de ejemplo de la guía son válidas para la ingesta."""
    pkg = tmp_path / "in"
    templates.write_template(pkg, "P-TECH")
    m = _manifest()
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf8")
    for tname in sp.PROFILE_TABLES["P-TECH"]:
        t = sp.TABLES[tname]
        cols = ",".join(c.name for c in templates.user_columns(t))
        (pkg / f"{tname}.csv").write_text(
            cols + "\n" + ",".join(templates.example_row(t)) + "\n", encoding="utf8"
        )
    for extra in ("calendar", "price_adjustment_events"):
        (pkg / f"{extra}.csv").unlink()
    res = ingest.ingest_package(pkg, tmp_path / "out", "P-TECH")
    assert res["ok"], [i.render() for i in res["issues"]]
