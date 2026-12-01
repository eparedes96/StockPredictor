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

    assert _resolve_gate(args, "train", "h", logging.getLogger("t")) is None
    args = build_parser().parse_args(
        ["build-dataset", "--interim-dir", "x", "--horizon", "90", "--legacy-no-gate"]
    )
    g = _resolve_gate(args, "train", "h", logging.getLogger("t"))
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
