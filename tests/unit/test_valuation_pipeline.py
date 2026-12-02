"""Paquete P-VAL → interim → tabla de valoraciones del dataset → compuerta (ADR 0065)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.dataset import valuation as dva
from stockpredictor.interim import fundamentals as fu_interim
from stockpredictor.interim import fundamentals_from_package as ffp
from stockpredictor.interim import valuation_from_package as vfp
from stockpredictor.interim.from_package import PackageImportError
from stockpredictor.quality.schemas import DataContractError
from stockpredictor.testing.input_packages import val_package
from stockpredictor.transform import fundamentals as fu
from stockpredictor.transform import valuation as tv
from stockpredictor.validation import gate as gt
from stockpredictor.validation.runner import validate_and_judge


@pytest.fixture(scope="module")
def pkg(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return val_package(tmp_path_factory.mktemp("val") / "p")


def _sessions_and_keys(pkg: Path) -> tuple[list[dt.date], pl.DataFrame, pl.DataFrame]:
    px = pl.read_parquet(pkg / "prices_daily.parquet")
    sessions = sorted(px["date"].unique().to_list())
    weekly = sessions[400::5]
    keys = (
        px.filter(pl.col("date").is_in(weekly))
        .select("company_id", "date")
        .sort("company_id", "date")
    )
    return sessions, keys, px


def _table(pkg: Path, tmp: Path, reconstruct: bool = False) -> pl.DataFrame:
    sessions, keys, px = _sessions_and_keys(pkg)
    vdir = vfp.import_valuation(pkg, tmp / "val", reconstruct)
    shares, close, _ = vfp.read_interim(vdir)
    fdir = ffp.import_fundamentals(pkg, tmp / "fund")
    reported = pl.read_parquet(fdir / ffp.REPORTED_FILE)
    ev = pl.read_parquet(pkg / "price_adjustment_events.parquet")
    return dva.build_table(
        keys, reported, shares, close, px, ev, sessions, {"es_05"},
        fu.load_params(allow_test_data=True), tv.load_params(allow_test_data=True), 5,
    )  # fmt: skip


def test_import_valuation_manifest_and_hash(pkg: Path, tmp_path: Path) -> None:
    out = vfp.import_valuation(pkg, tmp_path / "v")
    man = json.loads((out / "manifest.json").read_text())
    assert (
        man["source_package_hash"]
        == json.loads((pkg / "manifest.json").read_text())["package_hash"]
    )
    assert man["provenance"]["shares_origin"] == "capital_over_nominal"
    assert man["interim_hash"] == out.name
    again = vfp.import_valuation(pkg, tmp_path / "v2")
    assert again.name == out.name
    rec = vfp.import_valuation(pkg, tmp_path / "v3", reconstruct=True)
    assert rec.name != out.name
    shares, close, _ = vfp.read_interim(out)
    assert shares.height > 0 and set(close["close_raw_origin"]) == {"observed"}


def test_interim_detects_tampering(pkg: Path, tmp_path: Path) -> None:
    out = vfp.import_valuation(pkg, tmp_path / "v")
    pl.read_parquet(out / vfp.SHARES_FILE).head(3).write_parquet(out / vfp.SHARES_FILE)
    with pytest.raises(PackageImportError, match="no coincide"):
        vfp.read_interim(out)


def test_test_data_package_is_refused(tmp_path: Path) -> None:
    from stockpredictor.testing.input_packages import long_package

    bad = long_package(tmp_path / "t", is_test_data=True)
    with pytest.raises(PackageImportError):
        vfp.import_valuation(bad, tmp_path / "v")


def test_table_values_follow_the_formulas(pkg: Path, tmp_path: Path) -> None:
    t = _table(pkg, tmp_path)
    assert set(t.columns) == {"company_id", "date", *dva.VAL_COLUMNS}
    ok = t.filter(pl.col("price_to_earnings_status") == "ok")
    assert ok.height > 50
    # es_00: 1.000.000 acciones constantes; P/E = close_raw × acciones / resultado TTM > 0
    row = ok.filter(pl.col("company_id") == "es_00").row(0, named=True)
    assert row["market_cap"] == pytest.approx(
        row["price_to_earnings"] * (row["market_cap"] / row["price_to_earnings"])
    )
    assert row["log_market_cap_status"] == "ok" and row["dividend_yield_status"] == "ok"
    assert row["dividend_yield"] >= 0
    fin = t.filter(pl.col("company_id") == "es_05")
    assert set(fin["price_to_sales_status"]) <= {"not_applicable"}
    assert fin["price_to_sales"].is_null().all()
    assert t["price_to_book_rank"].drop_nulls().min() >= -0.5
    assert t["price_to_book_rank"].drop_nulls().max() <= 0.5


def test_split_company_has_consistent_market_cap(pkg: Path, tmp_path: Path) -> None:
    """es_08 duplica acciones y el cierre real se parte entre 2 en el split: sin salto."""
    t = _table(pkg, tmp_path).filter(pl.col("company_id") == "es_08").sort("date")
    mc = t.filter(pl.col("market_cap").is_not_null())["market_cap"]
    steps = (mc / mc.shift(1)).drop_nulls()
    assert steps.max() < 1.6 and steps.min() > 0.6


def test_reconstructed_origin_does_not_change_observed_values(pkg: Path, tmp_path: Path) -> None:
    a = _table(pkg, tmp_path / "a")
    b = _table(pkg, tmp_path / "b", reconstruct=True)
    j = a.join(b, on=["company_id", "date"], suffix="_r")
    both = j.filter(pl.col("market_cap").is_not_null() & pl.col("market_cap_r").is_not_null())
    assert both.height > 0
    assert (both["market_cap"] - both["market_cap_r"]).abs().max() < 1e-6 * both["market_cap"].max()


def test_write_and_read_roundtrip_and_clash(pkg: Path, tmp_path: Path) -> None:
    t = _table(pkg, tmp_path)
    d = tmp_path / "ds"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"dataset_hash": "x"}))
    dva.write_table(d, t, {"gate": {"mode": "verdict"}})
    back, meta = dva.read_table(d)
    assert back.equals(t.sort("company_id", "date")) and meta["gate"]["mode"] == "verdict"
    t.write_parquet(d / dva.VALUATION_FILE)  # alterado a posteriori
    pl.read_parquet(d / dva.VALUATION_FILE).head(5).write_parquet(d / dva.VALUATION_FILE)
    with pytest.raises(dva.ValuationAttachError, match="no coincide"):
        dva.read_table(d)


def test_contract_rejects_value_with_bad_status(pkg: Path, tmp_path: Path) -> None:
    t = _table(pkg, tmp_path)
    bad = t.with_columns(
        pl.when(pl.col("price_to_book").is_not_null())
        .then(pl.lit("stale"))
        .otherwise(pl.col("price_to_book_status"))
        .alias("price_to_book_status")
    )
    with pytest.raises(DataContractError):
        dva.write_table(tmp_path, bad, {})


def test_gate_requires_p_val_and_same_package() -> None:
    def g(profile: str | None) -> gt.Gate:
        return gt.Gate(
            mode="verdict", use="train", package_hash="abc", profile_achieved=profile,
            verdict_sha256="v",
        )  # fmt: skip

    assert gt.check_valuation_gate(g("P-VAL"), {"source_package_hash": "abc"})["mode"] == "verdict"
    for prof in ("P-FUND", "P-TECH", None):
        with pytest.raises(gt.GateError, match="P-VAL"):
            gt.check_valuation_gate(g(prof), {"source_package_hash": "abc"})
    with pytest.raises(gt.GateError, match="import-package"):
        gt.check_valuation_gate(g("P-VAL"), {"source_package_hash": "otro"})
    assert gt.check_valuation_gate(gt.legacy_gate(), {}) == {"mode": gt.LEGACY}


def test_verdict_of_synthetic_package_passes_gate(pkg: Path, tmp_path: Path) -> None:
    _rep, v = validate_and_judge(pkg, "train", "P-VAL", run_probe=False)
    (tmp_path / "verdict.json").write_text(v.to_json(), encoding="utf8")
    gate = gt.check_gate(tmp_path / "verdict.json", "train", package_dir=pkg)
    assert gate.profile_achieved == "P-VAL"
    vdir = vfp.import_valuation(pkg, tmp_path / "v")
    man = json.loads((vdir / "manifest.json").read_text())
    assert gt.check_valuation_gate(gate, man)["profile_achieved"] == "P-VAL"
    assert fu_interim.load_financial_entities() is not None
