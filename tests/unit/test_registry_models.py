"""Registro mínimo de baselines: definición, versión estable y escritura única."""

import json
import shutil

import yaml

from stockpredictor.registry import models as reg


def test_definitions_cover_three_signals_and_market_per_horizon():
    defs = reg.baseline_definitions([90, 365])
    ids = {(d.model_id, d.horizon_days) for d in defs}
    assert len(defs) == 8
    assert ("baseline_expanding_mean_market", 365) in ids
    assert {d.kind for d in defs} == {"cs_score", "market_return"}
    assert all(d.model_version.startswith("rule-") for d in defs)


def test_signal_formula_matches_features_config():
    cfg = yaml.safe_load(open("configs/features.yaml", encoding="utf8"))
    assert cfg["baselines"] == {
        "momentum_12_1": "momentum_12_1",
        "reversal_1m": "-ret_21d",
        "low_vol_60": "-vol_60",
    }


def test_version_is_stable_and_changes_with_definition(tmp_path):
    a = reg.baseline_definitions([90])
    b = reg.baseline_definitions([90])
    assert [d.model_version for d in a] == [d.model_version for d in b]
    cfg = tmp_path / "configs"
    shutil.copytree("configs", cfg)
    pre = yaml.safe_load((cfg / "preregistered.yaml").read_text(encoding="utf8"))
    pre["window_min_coverage"] = 0.5
    (cfg / "preregistered.yaml").write_text(yaml.safe_dump(pre), encoding="utf8")
    c = reg.baseline_definitions([90], config_dir=cfg)
    assert {d.model_version for d in a} != {d.model_version for d in c}


def test_register_writes_metadata_once(tmp_path):
    d = reg.baseline_definitions([90])[0]
    p = reg.register_baseline(tmp_path, "ibex35", d, commit="abc")
    assert (
        p
        == tmp_path
        / "ibex35"
        / "h90"
        / "baselines"
        / d.model_id
        / d.model_version
        / "metadata.json"
    )
    meta = json.loads(p.read_text(encoding="utf8"))
    assert meta["model_type"] == "rule" and meta["status"] == "baseline"
    assert (
        meta["git_commit"] == "abc" and meta["survivorship_label"] == "con sesgo de supervivencia"
    )
    first = p.read_text(encoding="utf8")
    reg.register_baseline(tmp_path, "ibex35", d, commit="otro")
    assert p.read_text(encoding="utf8") == first  # inmutable
