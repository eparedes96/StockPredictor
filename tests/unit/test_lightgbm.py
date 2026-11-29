"""CV-9: LightGBM como prueba de interfaz (datos sintéticos, sin red, sin pandas)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest
import yaml

from cv8_helpers import make_inputs, run, small_config
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_signed
from stockpredictor.training import folds as fo
from stockpredictor.training import lightgbm as lg
from stockpredictor.training import run as tr


def results(run_dir: Path):
    return json.loads((run_dir / "run.json").read_text(encoding="utf8"))


def lgbm_run(p, ds, inter, cfg, tag="a", **kw):
    return run(p, ds, inter, cfg, tag=tag, candidate_id=lg.CANDIDATE_ID, **kw)


@pytest.fixture(scope="module")
def noise(tmp_path_factory):
    p = tmp_path_factory.mktemp("lg_noise")
    ds, inter = make_inputs(p, signal=0.0)
    return p, ds, inter, small_config(p)


@pytest.fixture(scope="module")
def signal(tmp_path_factory):
    p = tmp_path_factory.mktemp("lg_signal")
    ds, inter = make_inputs(p, signal=0.0015)
    return p, ds, inter, small_config(p)


def test_smoke_config_is_frozen_and_shallow():
    cfg = lg.load_smoke_config()
    prm = cfg["params"]
    assert cfg["role"] == "interface_smoke_test"
    assert prm["max_depth"] <= 3 and prm["num_leaves"] <= 7
    assert prm["deterministic"] is True and prm["n_jobs"] == 1
    assert "early_stopping_rounds" not in prm  # sin parada temprana: nada se ajusta con validación


def test_fit_predict_works_without_pandas(monkeypatch):
    monkeypatch.setitem(sys.modules, "pandas", None)  # cualquier ``import pandas`` falla
    rng = np.random.default_rng(0)
    df = pl.DataFrame({f"f{i}_rank": rng.uniform(-0.5, 0.5, 600) for i in range(3)})
    df = df.with_columns(
        pl.when(pl.col("f0_rank") > 0.45).then(None).otherwise(pl.col("f0_rank")).alias("f0_rank"),
        y_cs=pl.Series(rng.normal(size=600)),
    )
    cols = ("f0_rank", "f1_rank", "f2_rank")
    fit = lg.fit_lightgbm(df, cols, lg.load_smoke_config()["params"])
    pred = fit.predict(df)
    assert pred.shape == (600,) and np.isfinite(pred).all()  # los NaN de entrada no rompen
    assert abs(sum(fit.importances().values()) - 1.0) < 1e-9 or sum(fit.importances().values()) == 0


def test_fit_is_bitwise_deterministic():
    rng = np.random.default_rng(1)
    df = pl.DataFrame({f"f{i}_rank": rng.uniform(-0.5, 0.5, 800) for i in range(4)}).with_columns(
        y_cs=pl.Series(rng.normal(size=800))
    )
    cols = tuple(c for c in df.columns if c != "y_cs")
    prm = lg.load_smoke_config()["params"]
    a = lg.fit_lightgbm(df, cols, prm).predict(df)
    b = lg.fit_lightgbm(df, cols, prm).predict(df)
    assert np.array_equal(a, b)


def test_recovers_injected_signal(signal):
    p, ds, inter, cfg = signal
    r = results(lgbm_run(p, ds, inter, cfg))["results"]["signals"]["pred_cs"]
    assert r["label"] == "señal detectada"
    assert not r["leak_alarm"]


def test_does_not_invent_absent_signal(noise):
    p, ds, inter, cfg = noise
    r = results(lgbm_run(p, ds, inter, cfg))["results"]["signals"]["pred_cs"]
    assert r["label"] != "señal detectada"
    assert "con sesgo de supervivencia" in r["tags"]


def test_same_config_same_numbers_and_run_layout(noise):
    p, ds, inter, cfg = noise
    d1 = lgbm_run(p, ds, inter, cfg, tag="r1")
    d2 = lgbm_run(p, ds, inter, cfg, tag="r2")
    a, b = results(d1), results(d2)
    assert a["results"] == b["results"] and a["folds"] == b["folds"]
    assert d1.name.startswith("cv9_synth_h90_lightgbm_fixed_smoke_")
    assert a["config"]["early_stopping"] is False
    assert a["config"]["hyperparameters"] == lg.load_smoke_config()["params"]
    assert a["results"]["confirmatory"] == {}  # no es candidato: sin comparación confirmatoria
    assert "Ninguna: LightGBM es solo una prueba de interfaz" in (d1 / "informe.md").read_text(
        encoding="utf8"
    )
    assert not list((p / "models_r1").glob("**/metadata.json"))  # sin challenger
    assert a["meta"]["final_test_opened"] is False


def test_test_targets_never_influence_fold_predictions(noise):
    """Cambiar ``y_cs`` desde el inicio del test del fold 0 no altera sus predicciones."""
    _, ds, inter, cfg = noise
    pre = load_signed(cfg)
    val = yaml.safe_load((cfg / "validation.yaml").read_text(encoding="utf8"))
    inp = tr.load_inputs(ds, inter)
    plan = fo.walk_forward_splits(inp.decisions, inp.sessions, fo.FoldParams.from_config(pre, val))
    rows = inp.df.filter(tr.row_mask(None))
    cols = tr.feature_columns(None)
    prm = lg.load_smoke_config()["params"]
    first = plan.folds[0]
    start = first.test["date"].min()
    rng = np.random.default_rng(9)
    alt = rows.with_columns(
        pl.when(pl.col("date") >= start)
        .then(pl.Series(rng.normal(size=rows.height)))
        .otherwise(pl.col("y_cs"))
        .alias("y_cs")
    )
    a, _ = lg.walk_forward_predict_lgbm(rows, plan, cols, prm)
    b, _ = lg.walk_forward_predict_lgbm(alt, plan, cols, prm)
    f0 = lambda d: d.filter(pl.col("fold") == 0).sort(["date", "company_id"])["pred_cs"].to_numpy()  # noqa: E731
    assert np.array_equal(f0(a), f0(b))


def test_budget_counts_lightgbm_as_a_new_hash(tmp_path):
    ds, inter = make_inputs(tmp_path, signal=0.0)
    cfg = small_config(tmp_path, max_hashes=1)
    run(tmp_path, ds, inter, cfg)  # Ridge principal: 1 de 1
    with pytest.raises(tr.TrialBudgetExceeded):
        lgbm_run(tmp_path, ds, inter, cfg)


def test_lightgbm_has_no_ablations(noise):
    p, ds, inter, cfg = noise
    with pytest.raises(ValueError):
        run(p, ds, inter, cfg, ablation="robust_z", candidate_id=lg.CANDIDATE_ID, tag="x")


def test_preregistered_lightgbm_entry_untouched():
    pre = yaml.safe_load((CONFIG_DIR / "preregistered.yaml").read_text(encoding="utf8"))
    c = tr.candidate_spec(pre, lg.CANDIDATE_ID)
    assert c["role"] == "interface_smoke_test" and c["model"] == "lightgbm"


def test_pandas_is_not_a_base_dependency():
    # Si alguien lo instala en el entorno, el test no aplica; el núcleo no debe exigirlo.
    if importlib.util.find_spec("pandas") is not None:
        pytest.skip("pandas instalado en este entorno")
    assert "pandas" not in sys.modules
