"""CV-8: Ridge walk-forward, baselines y registro de runs (datos sintéticos, sin red)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import polars as pl
import pytest
import yaml

from cv8_helpers import make_inputs, run, small_config
from stockpredictor.dataset import assemble as asm
from stockpredictor.interim import prices as ip
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.training import folds as fo
from stockpredictor.training import ridge as rg
from stockpredictor.training import run as tr
from stockpredictor.transform import target
from stockpredictor.transform.panel import build_skeleton, sessions_table


def results(run_dir: Path):
    return json.loads((run_dir / "run.json").read_text(encoding="utf8"))


@pytest.fixture(scope="module")
def noise(tmp_path_factory):
    p = tmp_path_factory.mktemp("noise")
    ds, inter = make_inputs(p, signal=0.0)
    return p, ds, inter, small_config(p)


@pytest.fixture(scope="module")
def signal(tmp_path_factory):
    p = tmp_path_factory.mktemp("signal")
    ds, inter = make_inputs(p, signal=0.0015)
    return p, ds, inter, small_config(p)


def test_decision_table_from_dataset_matches_skeleton(noise):
    _, ds, inter, _ = noise
    inp = tr.load_inputs(ds, inter)
    px = pl.read_parquet(inter / ip.PRICES_FILE)
    sess = sessions_table(target.price_table(px))
    syn = make_synthetic(SyntheticSpec(n_companies=16, n_sessions=2600, seed=3))
    ref = fo.decision_table(build_skeleton(sess, syn.intervals, 90, "weekly"))
    cols = list(fo.DECISION_COLUMNS) + ["label_available"]
    assert inp.decisions.select(cols).equals(ref.select(cols))


def test_ridge_recovers_injected_signal(signal):
    p, ds, inter, cfg = signal
    out = run(p, ds, inter, cfg)
    r = results(out)["results"]["signals"]["pred_cs"]
    assert r["label"] == "señal detectada"
    assert r["subsample"]["mean_ic"] > 0.05
    assert not r["leak_alarm"]


def test_ridge_does_not_invent_absent_signal(noise):
    p, ds, inter, cfg = noise
    r = results(run(p, ds, inter, cfg))["results"]["signals"]["pred_cs"]
    assert r["label"] != "señal detectada"
    assert abs(r["subsample"]["mean_ic"]) < 0.08
    assert "con sesgo de supervivencia" in r["tags"]


def test_same_config_same_numbers(noise):
    p, ds, inter, cfg = noise
    a = results(run(p, ds, inter, cfg, tag="r1"))
    b = results(run(p, ds, inter, cfg, tag="r2"))
    assert a["results"] == b["results"] and a["folds"] == b["folds"]
    assert a["meta"]["config_hash"] == b["meta"]["config_hash"]


def test_predictions_never_touch_reserved_block_and_final_test_stays_closed(noise):
    p, ds, inter, cfg = noise
    out = run(p, ds, inter, cfg, tag="res")
    pred = pl.read_parquet(out / "predictions.parquet")
    inp = tr.load_inputs(ds, inter)
    pre = yaml.safe_load((cfg / "preregistered.yaml").read_text(encoding="utf8"))
    plan = fo.walk_forward_splits(inp.decisions, inp.sessions, fo.FoldParams.from_config(pre))
    assert pred["date"].max() < plan.reserve_start
    assert pred["label_end_date"].max() < plan.reserve_start
    assert results(out)["meta"]["final_test_opened"] is False
    assert not (p / "models_res" / "synth" / "h90" / "CHAMPION").exists()


def test_trial_budget_counts_hashes_and_reruns_are_free(tmp_path):
    ds, inter = make_inputs(tmp_path)
    cfg = small_config(tmp_path, max_hashes=2)
    run(tmp_path, ds, inter, cfg, tag="b")
    run(tmp_path, ds, inter, cfg, tag="b")  # mismo hash: no gasta presupuesto
    run(tmp_path, ds, inter, cfg, ablation="robust_z", tag="b")
    with pytest.raises(tr.TrialBudgetExceeded):
        run(tmp_path, ds, inter, cfg, ablation="no_close_only", tag="b")
    log = tr.read_trials(tmp_path / "exp_b" / "trials_log.csv")
    assert len(log) == 2


def test_ablations_change_hash_features_and_rows(noise):
    p, ds, inter, cfg = noise
    main = results(run(p, ds, inter, cfg, tag="m"))
    rz = results(run(p, ds, inter, cfg, ablation="robust_z", tag="m"))
    nc = results(run(p, ds, inter, cfg, ablation="no_close_only", tag="m"))
    assert (
        len({main["meta"]["config_hash"], rz["meta"]["config_hash"], nc["meta"]["config_hash"]})
        == 3
    )
    assert main["config"]["features"][0].endswith("_rank")
    assert rz["config"]["features"][0] == "ret_21d"
    assert nc["config"]["rows"] == "usable_adj_only"
    assert nc["meta"]["n_test_rows"] < main["meta"]["n_test_rows"]


def test_challenger_registered_with_preprocessor_and_no_champion(noise):
    p, ds, inter, cfg = noise
    run(p, ds, inter, cfg, tag="c")
    run(p, ds, inter, cfg, tag="c")  # mismo hash: no duplica el challenger
    vers = list((p / "models_c" / "synth" / "h90").glob("v*"))
    assert len(vers) == 1
    meta = json.loads((vers[0] / "metadata.json").read_text(encoding="utf8"))
    assert (
        meta["status"] == "challenger"
        and meta["survivorship_label"] == "con sesgo de supervivencia"
    )
    state = json.loads((vers[0] / "preprocessor" / "state.json").read_text(encoding="utf8"))
    assert set(state["imputer"]["medians"]) == set(meta["features"])
    assert not (vers[0].parent / "CHAMPION").exists()


def test_neff_by_fold_written_to_dataset_manifest(noise):
    p, ds, inter, cfg = noise
    run(p, ds, inter, cfg, tag="n")
    man = json.loads((ds / asm.MANIFEST_FILE).read_text(encoding="utf8"))
    assert man["n_eff_by_fold"] and "n_eff" in man["n_eff_by_fold"][0]
    asm.read_dataset(ds)  # el hash de contenido no cambia


def test_input_mismatch_when_interim_differs(noise):
    p, ds, inter, cfg = noise
    other = p / "interim2"
    shutil.copytree(inter, other)
    m = json.loads((other / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    m["interim_hash"] = "otro"
    (other / ip.MANIFEST_FILE).write_text(json.dumps(m), encoding="utf8")
    with pytest.raises(tr.InputMismatch):
        tr.load_inputs(ds, other)


def test_paired_difference_zero_for_identical_signals(noise):
    p, ds, inter, cfg = noise
    pred = pl.read_parquet(run(p, ds, inter, cfg, tag="d") / "predictions.parquet")
    pre = yaml.safe_load((cfg / "preregistered.yaml").read_text(encoding="utf8"))
    d = tr.paired_difference(pred.with_columns(b=pl.col("pred_cs")), "pred_cs", "b", 90, pre, 50, 1)
    assert d["mean_diff_all_dates"] == pytest.approx(0.0, abs=1e-12)


def test_imputer_median_is_train_only():
    tr_df = pl.DataFrame({"a": [1.0, 2.0, 3.0, None], "b": [None, None, 5.0, 7.0]})
    te_df = pl.DataFrame({"a": [100.0, None], "b": [None, -9.0]})
    imp = rg.MedianImputer().fit(tr_df, ["a", "b"])
    assert imp.medians == {"a": 2.0, "b": 6.0}
    out = imp.transform(te_df)
    assert out["a"].to_list() == [100.0, 2.0] and out["b"].to_list() == [6.0, -9.0]
    before = dict(imp.medians)
    imp.transform(pl.DataFrame({"a": [1e9], "b": [1e9]}))
    assert imp.medians == before  # transform no modifica el estado


def test_fit_ridge_recovers_known_linear_relation():
    rng = np.random.default_rng(0)
    x = rng.uniform(-0.5, 0.5, (4000, 3))
    y = 0.5 * x[:, 0] - 0.2 * x[:, 2] + rng.normal(0, 0.01, 4000)
    df = pl.DataFrame({"x0": x[:, 0], "x1": x[:, 1], "x2": x[:, 2], "y_cs": y})
    fit = rg.fit_ridge(df, ["x0", "x1", "x2"], alpha=0.01)
    assert fit.coef == pytest.approx([0.5, 0.0, -0.2], abs=0.02)
    pred = fit.predict(df)
    assert np.corrcoef(pred, y)[0, 1] > 0.99
