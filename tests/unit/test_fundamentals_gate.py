"""Puerta de fundamentales (F-4, ADR 0064): perfil P-FUND y procedencia del interim."""

from __future__ import annotations

from pathlib import Path

import pytest

from stockpredictor.testing.input_packages import long_package
from stockpredictor.validation import gate as gt
from stockpredictor.validation.runner import validate_and_judge


def _g(profile: str | None = "P-FUND", pkg: str = "abc", mode: str = "verdict") -> gt.Gate:
    return gt.Gate(
        mode=mode, use="train", package_hash=pkg, profile_achieved=profile, verdict_sha256="v"
    )


def test_fundamentals_gate_accepts_matching_package() -> None:
    meta = gt.check_fundamentals_gate(_g(), {"source_package_hash": "abc"})
    assert meta["mode"] == "verdict" and meta["package_hash"] == "abc"
    assert meta["profile_achieved"] == "P-FUND"
    assert gt.check_fundamentals_gate(_g("P-VAL"), {"source_package_hash": "abc"})["mode"]


@pytest.mark.parametrize("profile", ["P-TECH", None])
def test_fundamentals_gate_requires_p_fund(profile: str | None) -> None:
    with pytest.raises(gt.GateError, match="P-FUND"):
        gt.check_fundamentals_gate(_g(profile), {"source_package_hash": "abc"})


@pytest.mark.parametrize("src", [None, "otro"])
def test_fundamentals_gate_requires_same_package(src: str | None) -> None:
    with pytest.raises(gt.GateError, match="import-package"):
        gt.check_fundamentals_gate(_g(), {"source_package_hash": src})


def test_fundamentals_gate_legacy_is_noted() -> None:
    assert gt.check_fundamentals_gate(gt.legacy_gate(), {}) == {"mode": gt.LEGACY}


def test_check_gate_carries_profile(tmp_path: Path) -> None:
    pkg = long_package(tmp_path / "pkg", is_test_data=False)
    _rep, v = validate_and_judge(pkg, "train", run_probe=False)
    (pkg / "verdict.json").write_text(v.to_json(), encoding="utf8")
    assert gt.check_gate(pkg / "verdict.json", "train").profile_achieved == "P-TECH"
