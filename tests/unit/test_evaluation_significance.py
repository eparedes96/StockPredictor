import math

import numpy as np
import polars as pl
import pytest

from eval_synthetic import HORIZON_DAYS, make_eval_panel
from stockpredictor.evaluation import significance as sg

KW = {"effect": 0.05, "min_names": 10, "survivorship_bias": True, "n_perm": 300, "n_boot": 500}


def test_result_label_follows_adr_0019():
    assert sg.result_label(0.10, 0.001, 0.12, 0.05) == "señal detectada"
    assert sg.result_label(0.10, 0.001, 0.02, 0.05) == "señal detectada"
    assert sg.result_label(0.01, 0.40, 0.04, 0.05) == "sin señal con potencia suficiente"
    assert sg.result_label(0.01, 0.40, 0.116, 0.05) == "no concluyente"
    assert sg.result_label(-0.10, 0.001, 0.12, 0.05) == "no concluyente"  # signo contrario
    assert sg.result_label(0.10, float("nan"), float("nan"), 0.05) == "no concluyente"


def test_block_indices_are_contiguous_blocks_of_right_shape():
    rng = np.random.default_rng(0)
    idx = sg.block_indices(50, 7, 20, rng)
    assert idx.shape == (20, 50)
    assert idx.min() >= 0 and idx.max() < 50
    assert (np.diff(idx[:, :7], axis=1) == 1).all()  # primer bloque contiguo
    short = sg.block_indices(5, 9, 3, rng)  # bloque mayor que la muestra
    assert short.shape == (3, 5)


def test_block_length_covers_horizon():
    p = make_eval_panel(n_dates=40, n_names=3)
    d = p["date"].unique().sort()
    assert sg.block_length(d, HORIZON_DAYS) == 13  # fechas semanales, 91 días
    assert sg.block_length(d, 1) == 1


def test_block_bootstrap_known_mean_and_reproducible():
    rng = np.random.default_rng(3)
    x = rng.normal(0.5, 1.0, 400)
    a = sg.block_bootstrap(x, 5, n_boot=800, seed=1)
    b = sg.block_bootstrap(x, 5, n_boot=800, seed=1)
    assert a == b
    assert a["stat"] == pytest.approx(x.mean())
    assert a["ci_low"] < 0.5 < a["ci_high"]
    assert a["p"] < 0.01
    null = sg.block_bootstrap(rng.normal(0, 1, 400), 5, n_boot=800, seed=1)
    assert null["p"] > 0.05 or null["ci_low"] < 0 < null["ci_high"]
    assert sg.block_bootstrap(np.array([1.0, 2.0]), 2) == {"n": 2}


def test_subsample_test_matches_manual_t():
    from scipy import stats

    from stockpredictor.evaluation import metrics, windows

    p = make_eval_panel(rho=0.15, seed=2)
    ic = metrics.rank_ic_by_date(p, "signal", 10)
    res = sg.subsample_test(ic, HORIZON_DAYS)
    subs = windows.subsample_indices(
        windows.date_days(ic["entry_date"]), windows.date_days(ic["label_end_date"]), HORIZON_DAYS
    )
    vals = ic["ic"].to_numpy()
    ps = [stats.ttest_1samp(vals[i], 0.0).pvalue for i in subs]
    assert res["n_offsets"] == len(subs)
    assert res["p_primary"] == pytest.approx(float(np.median(ps)), rel=1e-9, abs=1e-15)
    assert res["mean_ic"] == pytest.approx(float(np.mean([vals[i].mean() for i in subs])))
    assert res["offset_min"] <= res["mean_ic"] <= res["offset_max"]


# --- P6.0: validación del sistema con tres escenarios sintéticos -----------------------------


def test_scenario_known_signal_is_recovered():
    p = make_eval_panel(rho=0.15, seed=1)
    r = sg.evaluate_signal(p, "signal", HORIZON_DAYS, **KW)
    s = r["subsample"]
    assert r["label"] == "señal detectada"
    assert s["ci_low"] < 0.15 < s["ci_high"]  # el IC verdadero cae en el intervalo
    assert abs(s["mean_ic"] - 0.15) < 0.04
    assert r["bootstrap"]["ci_low"] > 0 and r["permutation"]["p_sub_median"] < 0.05
    assert not r["leak_alarm"]
    assert "con sesgo de supervivencia" in r["tags"]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_scenario_no_signal_is_not_invented(seed):
    p = make_eval_panel(rho=0.0, seed=seed)
    r = sg.evaluate_signal(p, "signal", HORIZON_DAYS, **KW)
    s = r["subsample"]
    assert r["label"] != "señal detectada"
    assert s["ci_low"] < 0 < s["ci_high"]
    assert r["permutation"]["p_sub_median"] > 0.05
    assert not r["leak_alarm"]


def test_scenario_injected_leak_is_detected():
    p = make_eval_panel(rho=0.0, leak=1.0, seed=1)
    r = sg.evaluate_signal(p, "leaky", HORIZON_DAYS, **KW)
    assert r["label"] == "señal detectada"
    assert r["leak_alarm"] is True
    clean = sg.evaluate_signal(p, "signal", HORIZON_DAYS, **KW)
    assert clean["leak_alarm"] is False


def test_real_targets_permuted_within_date_are_compatible_with_zero():
    p = make_eval_panel(rho=0.15, seed=1)
    rng = np.random.default_rng(11)
    shuffled = p.with_columns(
        y_cs=pl.col("y_cs").shuffle(seed=int(rng.integers(1_000_000))).over("date")
    )
    r = sg.evaluate_signal(shuffled, "signal", HORIZON_DAYS, **KW)
    s = r["subsample"]
    assert r["label"] != "señal detectada"
    assert s["ci_low"] < 0 < s["ci_high"]
    assert r["permutation"]["p_sub_median"] > 0.05


def test_label_by_mde_and_design_tag():
    # pocas fechas: MDE alto → "no concluyente por diseño" aunque no haya señal
    p = make_eval_panel(n_dates=130, rho=0.0, seed=2)
    r = sg.evaluate_signal(p, "signal", HORIZON_DAYS, **KW)
    assert r["mde"] > 0.05 and r["design_inconclusive"] and r["label"] == "no concluyente"
    assert "no concluyente por diseño" in r["tags"]
    # muchas fechas y N_eff alto: MDE <= 0,05 → "sin señal con potencia suficiente"
    big = make_eval_panel(n_dates=2600, n_names=40, rho=0.0, seed=3)
    r2 = sg.evaluate_signal(big, "signal", HORIZON_DAYS, **KW)
    assert r2["mde"] <= 0.05 and r2["label"] == "sin señal con potencia suficiente"
    assert not r2["design_inconclusive"]


def test_survivorship_flag_is_explicit_and_drives_tag():
    p = make_eval_panel(n_dates=130, seed=2)
    kw = {**KW, "survivorship_bias": False}
    assert (
        "con sesgo de supervivencia"
        not in sg.evaluate_signal(p, "signal", HORIZON_DAYS, **kw)["tags"]
    )
    with pytest.raises(TypeError):
        sg.evaluate_signal(p, "signal", HORIZON_DAYS, effect=0.05, min_names=10)  # type: ignore[call-arg]


def test_evaluate_signal_is_reproducible_and_handles_short_panels():
    p = make_eval_panel(n_dates=200, rho=0.1, seed=4)
    a = sg.evaluate_signal(p, "signal", HORIZON_DAYS, **KW)
    b = sg.evaluate_signal(p, "signal", HORIZON_DAYS, **KW)
    assert a == b
    tiny = sg.evaluate_signal(p.head(30), "signal", HORIZON_DAYS, **KW)
    assert tiny["label"] == "no concluyente" and tiny["n_dates"] < 3


def test_evaluate_forecast_r2_and_intervals():
    p = make_eval_panel(rho=0.0, seed=5)
    mu = float(p["y"].mean())
    perfect = p.with_columns(pred=pl.col("y"), bench=pl.lit(mu))
    r = sg.evaluate_forecast(perfect, "pred", "bench", HORIZON_DAYS, n_boot=200)
    assert r["rmse"] == pytest.approx(0.0, abs=1e-12) and r["r2_oos"] == pytest.approx(1.0)
    same = p.with_columns(pred=pl.lit(mu), bench=pl.lit(mu))
    r0 = sg.evaluate_forecast(same, "pred", "bench", HORIZON_DAYS, n_boot=200)
    assert r0["r2_oos"] == pytest.approx(0.0, abs=1e-12)
    assert r0["rmse_ci_low"] <= r0["rmse"] <= r0["rmse_ci_high"]
    bad = p.with_columns(pred=pl.lit(mu + 0.5), bench=pl.lit(mu))
    rb = sg.evaluate_forecast(bad, "pred", "bench", HORIZON_DAYS, n_boot=200)
    assert rb["r2_oos"] < 0 and rb["rmse"] > r0["rmse"]
    assert rb["rmse"] == pytest.approx(math.sqrt(((p["y"] - mu - 0.5) ** 2).mean()))
    empty = sg.evaluate_forecast(p.head(0), "pred" if False else "y", "y", HORIZON_DAYS)
    assert empty == {"n_rows": 0}
