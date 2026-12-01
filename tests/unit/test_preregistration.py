from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from stockpredictor.evaluation import preregistration as pr


def test_repo_config_is_signed_and_complete() -> None:
    pre = pr.load_signed()
    assert pre["min_train_years"] == 8
    assert pre["vertical_cut"]["max_config_hashes_per_horizon"] >= 1
    # Los candidatos usan solo las ocho técnicas de CV-3.
    ridge = pre["vertical_cut"]["candidates"][0]
    assert len(ridge["features"]) == 8
    assert pre["vertical_cut"]["final_test_opened_in_vertical_cut"] is False


def _copy(tmp_path: Path, mutate) -> Path:
    pre = yaml.safe_load((pr.CONFIG_DIR / "preregistered.yaml").read_text(encoding="utf8"))
    mutate(pre)
    (tmp_path / "preregistered.yaml").write_text(yaml.safe_dump(pre), encoding="utf8")
    return tmp_path


def test_rejects_provisional(tmp_path: Path) -> None:
    d = _copy(tmp_path, lambda p: p.update(status="provisional"))
    with pytest.raises(pr.PreregistrationError, match="firmado"):
        pr.load_signed(d)


@pytest.mark.parametrize("key", ["min_train_years", "min_test_years", "step_months"])
def test_rejects_null_quantity(tmp_path: Path, key: str) -> None:
    d = _copy(tmp_path, lambda p: p.update({key: None}))
    with pytest.raises(pr.PreregistrationError, match=key):
        pr.load_signed(d)


def test_rejects_null_nested(tmp_path: Path) -> None:
    d = _copy(tmp_path, lambda p: p["vertical_cut"]["liquidity"].update(min_value_eur=None))
    with pytest.raises(pr.PreregistrationError, match="min_value_eur"):
        pr.load_signed(d)


def test_phase2_block_is_complete_and_budget_fits() -> None:
    p2 = pr.load_phase2()
    assert p2["horizons"]["confirmatory_days"] == [90, 365]
    assert p2["horizons"]["exploratory_days"] == [30, 182]
    # Lo gastado en el corte vertical cuenta: h90 4 + 6 planificados = 10, h365 2 + 6 = 8.
    b = p2["trial_budget"]
    assert b["spent_before_phase2"][90] + sum(b["planned"].values()) == 10
    assert b["spent_before_phase2"][365] + sum(b["planned"].values()) == 8
    assert p2["availability"]["max_staleness_days"] is not None
    # La referencia es baja volatilidad 60 y la familia confirmatoria tiene dos contrastes.
    assert p2["reference"]["primary"] == "low_vol_60"
    assert len(p2["multiplicity"]["confirmatory_family"]) == 2


def test_phase2_features_are_closed_and_valuation_off() -> None:
    p2 = pr.load_phase2()
    closed = set(p2["fundamentals"]["features"])
    for cand in p2["candidates"]:
        fund = [f for f in cand["features"] if f in closed]
        assert set(fund) <= closed
    assert p2["fundamentals"]["valuation_features"] == "disabled"
    assert p2["fundamentals"]["historical_sector_as_feature"] == "forbidden"


def test_phase2_rejects_budget_over_cap(tmp_path: Path) -> None:
    d = _copy(
        tmp_path,
        lambda p: p["phase2_signal"]["trial_budget"]["planned"].update(co2=5),
    )
    with pytest.raises(pr.PreregistrationError, match="presupuesto de hashes"):
        pr.load_phase2(d)


def test_phase2_rejects_null_and_missing(tmp_path: Path) -> None:
    d = _copy(
        tmp_path,
        lambda p: p["phase2_signal"]["availability"].update(max_staleness_days=None),
    )
    with pytest.raises(pr.PreregistrationError, match="max_staleness_days"):
        pr.load_phase2(d)
    d2 = _copy(tmp_path, lambda p: p.pop("phase2_signal"))
    with pytest.raises(pr.PreregistrationError, match="phase2_signal"):
        pr.load_phase2(d2)
