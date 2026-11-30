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
