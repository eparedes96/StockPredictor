"""Aceptación de P-VAL de extremo a extremo con un paquete sintético (ADR 0065).

validar → importar (precios, fundamentales, valoraciones) → ``build-dataset`` con compuerta →
tabla de valoraciones → rechazos de la compuerta. Todo por la CLI, sin red ni datos reales. Las
valoraciones siguen apagadas en los modelos: el test comprueba que la tabla existe, que no cambia
``dataset_hash`` y que la configuración de los modelos no se toca.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import yaml

from stockpredictor.cli import main
from stockpredictor.dataset import valuation as dva
from stockpredictor.testing.input_packages import val_package
from stockpredictor.validation import gate as gt
from stockpredictor.validation.runner import validate_and_judge

REPO = Path(__file__).resolve().parents[2]


def _validated(tmp: Path, profile: str = "P-VAL", **kw: Any) -> tuple[Path, Path, Any]:
    pkg = val_package(tmp / "pkg", **kw)
    _rep, v = validate_and_judge(pkg, "train", profile, run_probe=False)
    assert v.status != "NO_APTO", v.blocking
    (tmp / "verdict.json").write_text(v.to_json(), encoding="utf8")
    return pkg, tmp / "verdict.json", v


def _import(pkg: Path, tmp: Path, *extra: str) -> dict[str, Path]:
    dirs = {k: tmp / k for k in ("prices", "fund", "val")}
    argv = [
        "import-package", "--package", str(pkg), "--out", str(dirs["prices"]),
        "--fundamentals-out", str(dirs["fund"]), "--valuation-out", str(dirs["val"]), *extra,
    ]  # fmt: skip
    assert main(argv) == 0
    return {k: next(p.glob("*")) for k, p in dirs.items()}


def _build(
    interim: Path, verdict: Path, pkg: Path, tmp: Path, *extra: str, name: str = "ds"
) -> int:
    argv = [
        "build-dataset", "--interim-dir", str(interim), "--horizon", "90",
        "--verdict", str(verdict), "--package", str(pkg),
        "--out-dir", str(tmp / name), "--runs-dir", str(tmp / "runs"), *extra,
    ]  # fmt: skip
    return main(argv)


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp = tmp_path_factory.mktemp("accept")
    pkg, verdict, v = _validated(tmp)
    d = _import(pkg, tmp)
    out: dict[str, Any] = {"tmp": tmp, "pkg": pkg, "verdict": verdict, "v": v, "dirs": d}
    assert _build(d["prices"], verdict, pkg, tmp, name="plain") == 0
    fd, vd = ("--fundamentals-dir", str(d["fund"])), ("--valuation-dir", str(d["val"]))
    assert _build(d["prices"], verdict, pkg, tmp, *fd, name="fund") == 0
    assert _build(d["prices"], verdict, pkg, tmp, *fd, *vd, name="val") == 0
    for name in ("plain", "fund", "val"):
        (m,) = (tmp / name / "fictx" / "h90").glob("*/manifest.json")
        out[name] = m.parent
    return out


def test_verdict_reaches_p_val(built: dict[str, Any]) -> None:
    v = built["v"]
    assert v.profile_achieved == "P-VAL" and v.metrics["p_val_blockers"] == []


def test_valuation_table_is_attached_and_does_not_change_the_dataset(built: dict[str, Any]) -> None:
    man = json.loads((built["val"] / "manifest.json").read_text())
    assert man["valuation"]["gate"]["profile_achieved"] == "P-VAL"
    assert man["valuation"]["rows"] > 0 and man["fundamentals"]["gate"]["mode"] == "verdict"
    plain = json.loads((built["plain"] / "manifest.json").read_text())
    assert man["dataset_hash"] == plain["dataset_hash"] and built["val"].name == built["plain"].name
    table, meta = dva.read_table(built["val"])
    feats = (
        pl.read_parquet(built["val"] / "features.parquet")
        if (built["val"] / "features.parquet").exists()
        else None
    )
    if feats is not None:
        assert (
            table.select("company_id", "date")
            .sort("company_id", "date")
            .equals(feats.select("company_id", "date").sort("company_id", "date"))
        )
    assert set(dva.VAL_COLUMNS) <= set(table.columns)
    assert table["price_to_earnings"].drop_nulls().len() > 100
    assert table["price_to_earnings_rank"].drop_nulls().len() > 100
    assert meta["provenance"]["shares_origin"] == "capital_over_nominal"


def test_valuations_stay_off_in_models(built: dict[str, Any]) -> None:
    cfg = yaml.safe_load((REPO / "configs" / "valuation.yaml").read_text(encoding="utf8"))
    assert cfg["models_enabled"] is False
    pre = yaml.safe_load((REPO / "configs" / "preregistered.yaml").read_text(encoding="utf8"))
    assert "valuation_features: disabled" in (REPO / "configs" / "preregistered.yaml").read_text()
    assert pre is not None


def test_gate_requires_fundamentals_dir(built: dict[str, Any]) -> None:
    d = built["dirs"]
    rc = _build(
        d["prices"], built["verdict"], built["pkg"], built["tmp"],
        "--valuation-dir", str(d["val"]), name="no_fund",
    )  # fmt: skip
    assert rc == 2


def test_gate_rejects_package_below_p_val(tmp_path: Path) -> None:
    pkg, verdict, v = _validated(tmp_path, "P-FUND", n_points=12)
    assert v.profile_achieved != "P-VAL"
    d = _import(pkg, tmp_path)
    rc = _build(
        d["prices"], verdict, pkg, tmp_path,
        "--fundamentals-dir", str(d["fund"]), "--valuation-dir", str(d["val"]),
    )  # fmt: skip
    assert rc == 2


def test_gate_rejects_valuation_from_another_package(built: dict[str, Any], tmp_path: Path) -> None:
    other = val_package(tmp_path / "other", seed=77)
    d = _import(other, tmp_path)
    b = built["dirs"]
    rc = _build(
        b["prices"], built["verdict"], built["pkg"], built["tmp"],
        "--fundamentals-dir", str(b["fund"]), "--valuation-dir", str(d["val"]), name="mismatch",
    )  # fmt: skip
    assert rc == 2


def test_reconstruct_flag_changes_the_interim(built: dict[str, Any], tmp_path: Path) -> None:
    d = _import(built["pkg"], tmp_path, "--reconstruct-close-raw")
    assert d["val"].name != built["dirs"]["val"].name
    man = json.loads((d["val"] / "manifest.json").read_text())
    assert man["reconstruct_close_raw"] is True


def test_legacy_no_gate_is_noted(built: dict[str, Any], tmp_path: Path) -> None:
    d = built["dirs"]
    argv = [
        "build-dataset", "--interim-dir", str(d["prices"]), "--horizon", "90",
        "--legacy-no-gate", "--fundamentals-dir", str(d["fund"]),
        "--valuation-dir", str(d["val"]), "--out-dir", str(tmp_path / "ds"),
        "--runs-dir", str(tmp_path / "runs"),
    ]  # fmt: skip
    assert main(argv) == 0
    (m,) = (tmp_path / "ds" / "fictx" / "h90").glob("*/manifest.json")
    assert json.loads(m.read_text())["valuation"]["gate"] == {"mode": gt.LEGACY}
