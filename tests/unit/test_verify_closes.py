"""``verify-closes``: muestra estratificada y tasa de aciertos (ADR 0065)."""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl

from stockpredictor.cli import main
from stockpredictor.quality.input_spec import load_thresholds
from stockpredictor.testing.input_packages import val_package
from stockpredictor.transform import valuation as tv
from stockpredictor.validation import package as pk
from stockpredictor.validation import verify_closes as vc


def _tables(pkg: Path) -> dict[str, pl.DataFrame]:
    _m, tables, _a, _p, _l0 = pk.load_package(pkg)
    return tables


def test_sample_is_deterministic_and_stratified(tmp_path: Path) -> None:
    tables = _tables(val_package(tmp_path / "p"))
    cfg = tv.load_config()["verification"]
    s1, cov1 = vc.build_sample(tables, 40, 0, cfg)
    s2, _ = vc.build_sample(tables, 40, 0, cfg)
    s3, _ = vc.build_sample(tables, 40, 1, cfg)
    assert s1.equals(s2) and not s1.equals(s3)
    assert s1.height == 40 and s1.select("company_id", "date").is_duplicated().sum() == 0
    assert s1["value"].is_null().all()
    assert cov1["financial"] >= cfg["min_financial"]
    assert cov1["split_after"] >= cfg["min_split_after"]
    assert cov1["exited"] >= cfg["min_exited"]
    assert cov1["companies"] >= cfg["min_companies"]
    assert not cov1["unmet"], cov1


def test_sample_reports_unmet_strata(tmp_path: Path) -> None:
    tables = _tables(val_package(tmp_path / "p"))
    tables["companies"] = tables["companies"].with_columns(pl.lit(False).alias("is_financial"))
    _, cov = vc.build_sample(tables, 40, 0, tv.load_config()["verification"])
    assert any("financieras" in u for u in cov["unmet"])


def test_hit_report(tmp_path: Path) -> None:
    tables = _tables(val_package(tmp_path / "p"))
    th = load_thresholds()
    pts = tables["verification_points"].filter(pl.col("kind") == "close_raw")
    rep = vc.hit_report(pts, tables, th, "otro proveedor")
    assert rep["meets_all"] and rep["hit_rate"] == 1.0 and rep["compared"] >= 30
    bad = pts.with_columns(
        pl.when(pl.int_range(pl.len()) % 2 == 0)
        .then(pl.col("value") * 1.5)
        .otherwise(pl.col("value"))
        .alias("value")
    )
    rep = vc.hit_report(bad, tables, th, "otro proveedor")
    assert not rep["meets_all"] and rep["errors_over_error_tolerance"] > 0
    assert "NO CUMPLE" in vc.render_report(rep)
    small = vc.hit_report(pts.head(5), tables, th, "otro proveedor")
    assert not small["meets_sample"]


def test_cli_sample_then_report(tmp_path: Path) -> None:
    pkg = val_package(tmp_path / "p")
    out = tmp_path / "out"
    assert main(["verify-closes", "--package", str(pkg), "--out", str(out), "--n", "40"]) == 0
    sample = pl.read_csv(out / "verification_sample.csv", schema_overrides={"date": pl.Date})
    assert sample.height == 40
    cov = json.loads((out / "sample_coverage.json").read_text(encoding="utf8"))
    assert cov["unmet"] == []
    # contraste con los propios puntos del paquete (simulan la fuente independiente)
    pts = pl.read_parquet(pkg / "verification_points.parquet").filter(pl.col("kind") == "close_raw")
    pts.write_csv(tmp_path / "points.csv")
    assert (
        main(
            [
                "verify-closes",
                "--package",
                str(pkg),
                "--out",
                str(out),
                "--points",
                str(tmp_path / "points.csv"),
            ]
        )
        == 0
    )
    assert (out / "verification_report.md").exists()
    pts.head(5).write_csv(tmp_path / "few.csv")
    assert (
        main(
            [
                "verify-closes",
                "--package",
                str(pkg),
                "--out",
                str(out),
                "--points",
                str(tmp_path / "few.csv"),
            ]
        )
        == 1
    )
