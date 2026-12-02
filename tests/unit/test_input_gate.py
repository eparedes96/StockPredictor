"""Compuerta de entrada y conversión de datos existentes a paquete (ADR 0062, VI-6)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest
import yaml

from stockpredictor.cli import main
from stockpredictor.intake import convert_legacy
from stockpredictor.testing.input_packages import long_package
from stockpredictor.validation import gate as gt
from stockpredictor.validation.runner import validate_and_judge


def _validated(tmp: Path, use: str = "train", **kw: object) -> Path:
    pkg = long_package(tmp / "pkg", is_test_data=False, **kw)  # type: ignore[arg-type]
    _rep, v = validate_and_judge(pkg, use, run_probe=False)
    (pkg / "verdict.json").write_text(v.to_json(), encoding="utf8")
    return pkg


def _edit(path: Path, **changes: object) -> None:
    d = json.loads(path.read_text(encoding="utf8"))
    d.update(changes)
    path.write_text(json.dumps(d), encoding="utf8")


def _set_source(pkg: Path, interim_hash: str) -> None:
    """Simula un paquete que declara de qué interim deriva (sin rehacer su hash)."""
    _edit(pkg / "manifest.json", source_interim_hash=interim_hash)


def test_gate_accepts_current_verdict(tmp_path: Path) -> None:
    pkg = _validated(tmp_path)
    g = gt.check_gate(pkg / "verdict.json", "train")
    assert g.mode == "verdict" and g.use == "train" and g.status != "NO_APTO"
    assert g.package_hash == json.loads((pkg / "manifest.json").read_text())["package_hash"]
    assert g.verdict_sha256 and g.labels == json.loads((pkg / "verdict.json").read_text())["labels"]


@pytest.mark.parametrize(
    ("change", "text"),
    [
        ({"use": "infer"}, "uso"),
        ({"status": "NO_APTO", "blocking": ["x"]}, "NO_APTO"),
        ({"validator_version": "0"}, "versión del validador"),
        ({"contract_version": "0"}, "versión del contrato"),
        ({"thresholds_hash": "deadbeef"}, "umbrales"),
        ({"package_hash": "otro"}, "package_hash"),
    ],
)
def test_gate_rejects_stale_or_wrong_verdict(tmp_path: Path, change: dict, text: str) -> None:  # type: ignore[type-arg]
    pkg = _validated(tmp_path)
    _edit(pkg / "verdict.json", **change)
    with pytest.raises(gt.GateError, match=text):
        gt.check_gate(pkg / "verdict.json", "train")


def test_gate_missing_files_and_interim_link(tmp_path: Path) -> None:
    with pytest.raises(gt.GateError, match="no existe"):
        gt.check_gate(tmp_path / "nada.json", "train")
    pkg = _validated(tmp_path)
    with pytest.raises(gt.GateError, match="no deriva"):
        gt.check_gate(pkg / "verdict.json", "train", interim_hash="abc")
    # el paquete declara su interim, pero tocarlo después del veredicto invalida el hash
    _set_source(pkg, "abc")
    with pytest.raises(gt.GateError, match="manifiesto editado"):
        gt.check_gate(pkg / "verdict.json", "train", interim_hash="abc")


def test_gate_detects_tampered_table(tmp_path: Path) -> None:
    pkg = _validated(tmp_path)
    px = pl.read_parquet(pkg / "prices_daily.parquet")
    px.head(10).write_parquet(pkg / "prices_daily.parquet")
    with pytest.raises(gt.GateError, match="prices_daily no coincide"):
        gt.check_gate(pkg / "verdict.json", "train")


def test_legacy_gate_is_explicit() -> None:
    g = gt.legacy_gate()
    assert g.mode == gt.LEGACY and g.status is None


def test_cli_build_dataset_requires_gate_choice(tmp_path: Path) -> None:
    """Sin --verdict ni --legacy-no-gate no se construye nada (ni se llega a leer el interim)."""
    from stockpredictor.cli import _resolve_gate, build_parser

    args = build_parser().parse_args(["build-dataset", "--interim-dir", "x", "--horizon", "90"])
    import logging

    assert _resolve_gate(args, "train", Path("x"), logging.getLogger("t")) is None
    args = build_parser().parse_args(
        ["build-dataset", "--interim-dir", "x", "--horizon", "90", "--legacy-no-gate"]
    )
    g = _resolve_gate(args, "train", Path("x"), logging.getLogger("t"))
    assert g is not None and g.mode == gt.LEGACY


def test_train_eval_refuses_dataset_without_gate(tmp_path: Path) -> None:
    ds = tmp_path / "ds"
    ds.mkdir()
    (ds / "manifest.json").write_text(json.dumps({"horizon_days": 90}), encoding="utf8")
    argv = ["train-eval", "--horizon", "90", "--dataset-dir", str(ds), "--interim-dir", str(ds)]
    assert main(argv) == 2


def test_split_ratio() -> None:
    assert convert_legacy.split_ratio("4:1") == 4.0
    assert convert_legacy.split_ratio("1:25") == pytest.approx(0.04)
    assert convert_legacy.split_ratio("raro") is None
    assert convert_legacy.split_ratio(None) is None


def _legacy_inputs(tmp: Path) -> tuple[Path, Path, Path, dict[str, pl.DataFrame]]:
    """Reproduce en pequeño un interim de precios y la referencia de membresía del IBEX."""
    src = long_package(tmp / "src", is_test_data=False)
    tables = {
        n: pl.read_parquet(src / f"{n}.parquet") for n in ("prices_daily", "index_membership")
    }
    interim = tmp / "interim"
    interim.mkdir()
    tables["prices_daily"].write_parquet(interim / "prices_daily.parquet")
    ev = pl.DataFrame(
        {
            "company_id": ["es_00", "es_00", "es_00", "es_00"],
            "date": [
                dt.date(2010, 1, 4),
                dt.date(2010, 1, 5),
                dt.date(2010, 1, 6),
                dt.date(2010, 1, 6),
            ],
            "event_kind": ["split", "dividend", "adj_ratio_step", "close_jump"],
            "split_ratio": ["1:25", None, None, None],
            "amount": [None, 0.3, None, None],
        },
        schema_overrides={"split_ratio": pl.String, "amount": pl.Float64},
    )
    ev.write_parquet(interim / "price_adjustment_events.parquet")
    (interim / "manifest.json").write_text(
        json.dumps({"interim_hash": "feedc0de", "built_at": "2026-11-30T10:00:00+00:00"}),
        encoding="utf8",
    )
    ref = tmp / "reference" / "index_membership"
    ref.mkdir(parents=True)
    m = tables["index_membership"]
    legacy = pl.DataFrame(
        {
            "company_id": m["company_id"], "index_id": m["index_id"], "valid_from": m["valid_from"],
            # el CSV de referencia tiene valid_to exclusivo
            "valid_to": m["valid_to"] + dt.timedelta(days=1),
            "announcement_date": pl.Series([None] * m.height, dtype=pl.Date),
            "effective_date": m["valid_from"], "source": ["bme"] * m.height,
            "confidence": ["medium"] * m.height,
        }
    )  # fmt: skip
    legacy.write_csv(ref / "ibex35.csv")
    cfg = tmp / "ibex35.yaml"
    cfg.write_text(yaml.safe_dump({"currency": "EUR", "calendar": "XMAD"}), encoding="utf8")
    return interim, tmp / "reference", cfg, tables


def test_export_legacy_package_roundtrip_passes_gate(tmp_path: Path) -> None:
    interim, ref, cfg, tables = _legacy_inputs(tmp_path)
    out = tmp_path / "out"
    res = convert_legacy.export_legacy_package(interim, ref, cfg, out)
    assert res["source_interim_hash"] == "feedc0de"
    mem = pl.read_parquet(out / "index_membership.parquet").sort("company_id", "valid_from")
    orig = tables["index_membership"].sort("company_id", "valid_from")
    assert mem["valid_to"].to_list() == orig["valid_to"].to_list()  # exclusivo → inclusivo
    ev = pl.read_parquet(out / "price_adjustment_events.parquet")
    assert sorted(ev["event_kind"].to_list()) == ["dividend", "split"]  # sin saltos derivados
    assert ev.filter(pl.col("event_kind") == "split")["ratio"][0] == pytest.approx(0.04)
    rep, v = validate_and_judge(out, "train", run_probe=False)
    assert not rep.errors, rep.render()
    assert v.status in ("APTO", "APTO_CON_ETIQUETA")
    (out / "verdict.json").write_text(v.to_json(), encoding="utf8")
    g = gt.check_gate(out / "verdict.json", "train", interim_hash="feedc0de")
    assert g.source_interim_hash == "feedc0de" and g.package_hash == res["package_hash"]
    with pytest.raises(gt.GateError, match="no deriva"):
        gt.check_gate(out / "verdict.json", "train", interim_hash="otro")


def test_export_drops_events_after_last_price_date(tmp_path: Path) -> None:
    """Un evento con fecha ex posterior a la última barra no rompe el paquete (as_of = datos)."""
    interim, ref, cfg, _tables = _legacy_inputs(tmp_path)
    ev = pl.read_parquet(interim / "price_adjustment_events.parquet")
    last = pl.read_parquet(interim / "prices_daily.parquet")["date"].max()
    future = (
        ev.filter(pl.col("event_kind") == "dividend")
        .head(1)
        .with_columns(date=pl.lit(last + dt.timedelta(days=3)))
    )
    pl.concat([ev, future]).write_parquet(interim / "price_adjustment_events.parquet")
    out = tmp_path / "out"
    convert_legacy.export_legacy_package(interim, ref, cfg, out)
    m = json.loads((out / "manifest.json").read_text())
    assert m["as_of"] == str(last) and m["provenance"]["events_after_as_of_dropped"] == 1
    rep, v = validate_and_judge(out, "train", run_probe=False)
    assert not rep.errors, rep.render()
    assert v.status in ("APTO", "APTO_CON_ETIQUETA")


def _legacy_fundamentals(tmp: Path, company_ids: list[str]) -> Path:
    """Interim de fundamentales mínimo con el formato del legado (issuer_code, taxonomy...)."""
    rows = []
    for cid in company_ids:
        for v, av in ((0, dt.date(2010, 8, 20)), (1, dt.date(2011, 3, 1))):
            rows.append(
                {
                    "company_id": cid, "issuer_code": "X#GE", "scope": "consolidated",
                    "period_start": dt.date(2010, 1, 1), "period_end": dt.date(2010, 6, 30),
                    "period_type": "half_year", "fiscal_year": 2010, "concept": "revenue",
                    "version": v, "value": 100.0 + v, "value_status": "ok", "currency": "EUR",
                    "available_at": av, "available_at_estimated": False,
                    "available_at_source": "cnmv_detail", "source_filing_id": f"{cid}{v}",
                    "taxonomy": "ipp-gen-2008-01-01", "is_restated": v > 0,
                    "first_release_value": 100.0, "is_test_data": False,
                }
            )  # fmt: skip
    d = tmp / "fund"
    d.mkdir()
    pl.DataFrame(rows).write_parquet(d / "fundamentals_reported.parquet")
    (d / "manifest.json").write_text(
        json.dumps({"interim_hash": "fund0001", "inputs": {"snapshot": "2026-11-30"}}),
        encoding="utf8",
    )
    return d


def test_export_with_fundamentals_gives_p_fund_package(tmp_path: Path) -> None:
    interim, ref, cfg, _tables = _legacy_inputs(tmp_path)
    fund = _legacy_fundamentals(tmp_path, ["es_00", "es_01", "es_unknown"])
    out = tmp_path / "out"
    res = convert_legacy.export_legacy_package(interim, ref, cfg, out, fundamentals_dir=fund)
    m = json.loads((out / "manifest.json").read_text())
    assert m["source_fundamentals_interim_hash"] == "fund0001" and res["package_hash"]
    f = pl.read_parquet(out / "fundamentals_reported.parquet")
    assert set(f["company_id"]) == {"es_00", "es_01"}  # solo empresas de `companies`
    assert f["period_start_derived"].to_list() == [False] * f.height  # la real, no derivada
    assert sorted(f["version"].unique()) == [0, 1] and f["available_at"].min() == dt.date(
        2010, 8, 20
    )
    comp = pl.read_parquet(out / "companies.parquet")
    flags = dict(zip(comp["company_id"], comp["is_financial"], strict=True))
    assert flags["es_00"] is False and flags.get("es_02") is None  # sin cifras: no se afirma
    rep, v = validate_and_judge(out, "train", "P-FUND", run_probe=False)
    assert not rep.errors, rep.render()
    assert v.profiles["P-FUND"] in ("OK", "NO_APTO")  # aptitud real depende de la cobertura


# ---- VI-8: paquete manual → interim → dataset → entrenamiento, sin extractores (ADR 0063)
def _fict_package(tmp: Path, **kw: object) -> tuple[Path, Path]:
    pkg = long_package(
        tmp / "pkg",
        n_companies=16,
        years=14.0,
        n_exits=3,
        index_id="fictx",
        is_test_data=False,
        **kw,
    )  # type: ignore[arg-type]
    _rep, v = validate_and_judge(pkg, "train", run_probe=False)
    assert v.status != "NO_APTO", v.blocking
    (tmp / "verdict.json").write_text(v.to_json(), encoding="utf8")
    return pkg, tmp / "verdict.json"


def test_import_package_rejects_test_data_and_tampering(tmp_path: Path) -> None:
    from stockpredictor.interim import from_package as fp

    test_pkg = long_package(tmp_path / "t", is_test_data=True)
    with pytest.raises(fp.PackageImportError, match="prueba"):
        fp.import_package(test_pkg, tmp_path / "o")
    pkg = long_package(tmp_path / "p", is_test_data=False)
    pl.read_parquet(pkg / "prices_daily.parquet").head(5).write_parquet(
        pkg / "prices_daily.parquet"
    )
    with pytest.raises(fp.PackageImportError, match="L0"):
        fp.import_package(pkg, tmp_path / "o")


def test_ratio_text() -> None:
    from stockpredictor.interim.from_package import ratio_text

    assert ratio_text(4.0) == "4:1" and ratio_text(0.04) == "1:25" and ratio_text(None) is None


def test_manual_package_reaches_train_eval(tmp_path: Path) -> None:
    from stockpredictor.interim import from_package as fp

    pkg, verdict = _fict_package(tmp_path)
    interim = fp.import_package(pkg, tmp_path / "interim")
    im = json.loads((interim / "manifest.json").read_text())
    assert im["universe"]["index_id"] == "fictx" and im["source_package_hash"]
    ds_root, runs = tmp_path / "datasets", tmp_path / "runs"
    base = ["--interim-dir", str(interim), "--horizon", "90"]
    # sin veredicto no se construye; con el de otro paquete tampoco
    assert main(["build-dataset", *base, "--out-dir", str(ds_root), "--runs-dir", str(runs)]) == 2
    other = tmp_path / "otro"
    other.mkdir()
    other_pkg = long_package(other / "pkg", n_companies=16, years=14.0, seed=99, is_test_data=False)
    _r, v2 = validate_and_judge(other_pkg, "train", run_probe=False)
    (other / "verdict.json").write_text(v2.to_json(), encoding="utf8")
    bad = ["--verdict", str(other / "verdict.json"), "--package", str(other_pkg)]
    assert (
        main(["build-dataset", *base, *bad, "--out-dir", str(ds_root), "--runs-dir", str(runs)])
        == 2
    )
    ok = ["--verdict", str(verdict), "--package", str(pkg)]
    assert (
        main(["build-dataset", *base, *ok, "--out-dir", str(ds_root), "--runs-dir", str(runs)]) == 0
    )
    (ds,) = (ds_root / "fictx" / "h90").glob("*/manifest.json")
    dm = json.loads(ds.read_text())
    assert dm["universe"] == "fictx" and dm["input_gate"]["mode"] == "verdict"
    assert dm["input_gate"]["package_hash"] == im["source_package_hash"]
    rc = main(
        [
            "train-eval", "--horizon", "90", "--universe", "fictx",
            "--dataset-dir", str(ds.parent), "--interim-dir", str(interim),
            "--experiments-dir", str(tmp_path / "exp"), "--models-dir", str(tmp_path / "models"),
            "--no-register", "--permutations", "20", "--bootstrap", "20",
        ]
    )  # fmt: skip
    assert rc == 0
    runs_json = list((tmp_path / "exp").rglob("run.json"))
    assert runs_json and json.loads(runs_json[0].read_text())["meta"]["input_gate"]["status"]


def _fund_rows(ids: list[str], years: range) -> pl.DataFrame:
    rows = []
    for cid in ids:
        for y in years:
            for ptype, pend, av in (
                ("half_year", dt.date(y, 6, 30), dt.date(y, 8, 20)),
                ("year", dt.date(y, 12, 31), dt.date(y + 1, 3, 1)),
            ):
                for concept, val in (("revenue", 100.0), ("net_income", 10.0)):
                    rows.append(
                        {
                            "company_id": cid, "scope": "consolidated", "period_end": pend,
                            "period_type": ptype, "concept": concept, "version": 0,
                            "value": val + y % 7, "value_status": "ok", "currency": "EUR",
                            "available_at": av, "available_at_estimated": False,
                            "first_release_value": None, "is_restated": False,
                            "is_test_data": False,
                        }
                    )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"first_release_value": pl.Float64})


def test_fundamentals_package_reaches_dataset_table_through_gate(tmp_path: Path) -> None:
    """F-5: paquete P-FUND → veredicto → import-package → build-dataset con la tabla de
    fundamentales y su compuerta; con un veredicto sin P-FUND o sin el vínculo, se rechaza."""
    from stockpredictor.interim import from_package as fp

    ids = [f"es_{i:02d}" for i in range(16)]
    pkg = long_package(
        tmp_path / "pkg", n_companies=16, years=14.0, n_exits=3, index_id="fictx",
        is_test_data=False, profile="P-FUND",
        extra={"fundamentals_reported": _fund_rows(ids, range(2000, 2013))},
    )  # type: ignore[arg-type]  # fmt: skip
    _rep, v = validate_and_judge(pkg, "train", "P-FUND", run_probe=False)
    assert v.status != "NO_APTO" and v.profile_achieved in ("P-FUND", "P-VAL"), v.blocking
    verdict = tmp_path / "verdict.json"
    verdict.write_text(v.to_json(), encoding="utf8")
    interim = fp.import_package(pkg, tmp_path / "interim")
    from stockpredictor.interim import fundamentals_from_package as ffp

    fund = ffp.import_fundamentals(pkg, tmp_path / "fund")
    fm = json.loads((fund / "manifest.json").read_text())
    assert (
        fm["source_package_hash"] == json.loads((pkg / "manifest.json").read_text())["package_hash"]
    )
    ds_root, runs = tmp_path / "datasets", tmp_path / "runs"
    base = [
        "build-dataset", "--interim-dir", str(interim), "--horizon", "90",
        "--verdict", str(verdict), "--package", str(pkg),
        "--out-dir", str(ds_root), "--runs-dir", str(runs),
    ]  # fmt: skip
    # un interim de fundamentales de otro paquete no pasa la puerta
    _edit(fund / "manifest.json", source_package_hash="otro")
    assert main([*base, "--fundamentals-dir", str(fund)]) == 2
    _edit(fund / "manifest.json", source_package_hash=fm["source_package_hash"])
    assert main([*base, "--fundamentals-dir", str(fund)]) == 0
    (ds,) = (ds_root / "fictx" / "h90").glob("*/manifest.json")
    dm = json.loads(ds.read_text())
    assert dm["fundamentals"]["gate"]["mode"] == "verdict"
    assert dm["fundamentals"]["gate"]["package_hash"] == fm["source_package_hash"]
    assert dm["fundamentals"]["rows"] > 0
