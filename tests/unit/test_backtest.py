"""CV-10: backtest con costes y liquidez (valor conocido a mano, fuga, integración sintética)."""

from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np
import polars as pl
import pytest

from cv8_helpers import make_inputs, run, small_config
from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation import backtest_run as br
from stockpredictor.evaluation.preregistration import load_signed

D = dt.date
COSTS = bt.CostSpec(
    bps_per_side={"low": 10.0, "mid": 25.0, "high": 50.0},
    regimes=("epoch", "today"), itf_rate=0.002, itf_from=D(2021, 1, 16),
)  # fmt: skip

# Tres rebalanceos mensuales; entradas (cierre t+1) en 2020-12-01, 2021-02-01 y 2021-03-01.
DECISIONS = [(D(2020, 11, 30), D(2020, 12, 1)), (D(2021, 1, 29), D(2021, 2, 1)),
             (D(2021, 2, 26), D(2021, 3, 1))]  # fmt: skip
ENTRIES = [e for _, e in DECISIONS]
PX = {  # precio de entrada en cada una de las tres entradas
    "A": (100.0, 110.0, 121.0), "B": (100.0, 100.0, 100.0),
    "C": (100.0, 90.0, 81.0), "D": (100.0, 120.0, 144.0),
}  # fmt: skip


def toy_prices() -> pl.DataFrame:
    rows = [
        {"company_id": c, "date": d, "p_adj": p, "p_split": None, "p_raw": None}
        for c, ps in PX.items() for d, p in zip(ENTRIES, ps, strict=True)
    ]  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"p_split": pl.Float64, "p_raw": pl.Float64})


def toy_panel() -> pl.DataFrame:
    rank = {"D": 4.0, "A": 3.0, "B": 2.0, "C": 1.0}
    return pl.DataFrame(
        [
            {"company_id": c, "date": d, "entry_date": e, "sig": s}
            for d, e in DECISIONS
            for c, s in rank.items()
        ]  # fmt: skip
    )


def toy_ports(spec=None, panel=None):
    panel = toy_panel() if panel is None else panel
    spec = spec or bt.BacktestSpec(min_names=4, n_groups=2)
    sched = bt.monthly_schedule(panel)
    pairs = panel.join(sched, on=["date", "entry_date"]).select(
        "company_id", "date", "entry_date", "next_entry_date"
    )
    rets = bt.holding_returns(toy_prices(), pairs)
    liq = pl.DataFrame(
        schema={"company_id": pl.String, "date": pl.Date, "traded_value_20": pl.Float64,
                "has_volume": pl.Boolean}
    )  # fmt: skip
    return bt.build_portfolios(panel, "sig", rets, liq, sched, spec), rets, sched


def test_schedule_drops_last_rebalance_without_holding_period():
    sched = bt.monthly_schedule(toy_panel())
    assert sched["date"].to_list() == [DECISIONS[0][0], DECISIONS[1][0]]
    assert sched["next_entry_date"].to_list() == ENTRIES[1:]


def test_holding_returns_known_values():
    ports, rets, _ = toy_ports()
    r = {(c, d): x for c, d, x in rets.select("company_id", "date", "ret").iter_rows()}
    assert r[("A", DECISIONS[0][0])] == pytest.approx(0.10)
    assert r[("D", DECISIONS[0][0])] == pytest.approx(0.20)
    assert r[("C", DECISIONS[1][0])] == pytest.approx(-0.10)
    assert ports["long_top"].periods[0].gross == pytest.approx(0.5 * 0.20 + 0.5 * 0.10)


def test_delisted_name_uses_last_price_not_dropped():
    px = toy_prices().filter(~((pl.col("company_id") == "C") & (pl.col("date") == ENTRIES[1])))
    pairs = pl.DataFrame(
        {"company_id": ["C"], "date": [DECISIONS[0][0]], "entry_date": [ENTRIES[0]],
         "next_entry_date": [ENTRIES[1]]}
    )  # fmt: skip
    # sin precio de salida exacto y ninguno posterior dentro del periodo: no se puede valorar
    assert bt.holding_returns(px, pairs)["ret"].to_list() == [None]
    extra = pl.DataFrame(
        {"company_id": ["C"], "date": [D(2021, 1, 15)], "p_adj": [60.0], "p_split": [None],
         "p_raw": [None]}, schema_overrides={"p_split": pl.Float64, "p_raw": pl.Float64},
    )  # fmt: skip
    out = bt.holding_returns(pl.concat([px, extra]), pairs)
    assert out["ret"].to_list() == [pytest.approx(-0.40)]
    assert out["exited"].to_list() == [True]


def test_toy_portfolio_costs_hand_computed():
    ports, _, _ = toy_ports()
    p = ports["long_top"].periods
    # periodo 1: compra completa (2 nombres a 0,5): negociado 1, compras 1
    assert (p[0].traded, p[0].buys_long) == (pytest.approx(1.0), pytest.approx(1.0))
    # periodo 2: pesos derivados D 0,5*1,2/1,15 y A 0,5*1,1/1,15; reequilibrar a 0,5/0,5
    drift_d = 0.5 * 1.2 / 1.15
    assert p[1].buys_long == pytest.approx(0.5 - (1 - drift_d))
    assert p[1].traded == pytest.approx(2 * (drift_d - 0.5))
    # costes: entrada 1 (2020-12-01) sin ITF en epoch; entrada 2 (2021-02-01) con ITF
    mid_epoch = bt.net_returns(ports["long_top"], COSTS, "mid", "epoch")
    assert mid_epoch[0] == pytest.approx(0.15 - 25e-4 * 1.0)
    assert mid_epoch[1] == pytest.approx(p[1].gross - 25e-4 * p[1].traded - 0.002 * p[1].buys_long)
    today = bt.net_returns(ports["long_top"], COSTS, "mid", "today")
    assert today[0] == pytest.approx(0.15 - 25e-4 - 0.002)
    high = bt.net_returns(ports["long_top"], COSTS, "high", "epoch")
    assert high[0] == pytest.approx(0.15 - 50e-4)


def test_long_short_pays_costs_on_both_legs_and_itf_only_on_long_buys():
    ports, _, _ = toy_ports()
    p = ports["long_short"].periods[0]
    assert p.traded == pytest.approx(2.0) and p.buys_long == pytest.approx(1.0)
    assert p.gross == pytest.approx(0.15 - (0.5 * 0.0 + 0.5 * -0.10))  # largo D,A; corto B,C
    net = bt.net_returns(ports["long_short"], COSTS, "mid", "today")[0]
    assert net == pytest.approx(p.gross - 25e-4 * 2.0 - 0.002 * 1.0)


def test_rank_weighted_legs_sum_to_one_and_are_dollar_neutral():
    ids = ["a", "b", "c", "d", "e"]
    wl, ws = bt.scheme_weights(ids, [1.0, 2.0, 3.0, 4.0, 5.0], "rank_ls")
    assert sum(wl.values()) == pytest.approx(1.0) and sum(ws.values()) == pytest.approx(1.0)
    assert set(wl) == {"d", "e"} and set(ws) == {"a", "b"}  # el nombre central queda fuera
    assert wl["e"] > wl["d"] and ws["a"] > ws["b"]


def test_scheme_weights_tercile_ties_broken_by_id():
    ids = ["b", "a", "c", "d", "e", "f"]
    wl, ws = bt.scheme_weights(ids, [1.0] * 6, "long_short", 3)
    assert set(wl) == {"e", "f"} and set(ws) == {"a", "b"}


def test_min_names_skips_the_date():
    ports, _, _ = toy_ports(bt.BacktestSpec(min_names=5, n_groups=2))
    assert ports["long_top"].periods == []


def test_performance_known_values():
    r = np.array([0.10, -0.05, 0.02, 0.03])
    assert bt.max_drawdown(np.array([0.1, -0.5, 0.2])) == pytest.approx(-0.5)
    assert bt.max_drawdown(np.array([0.1, 0.1])) == pytest.approx(0.0)
    expect = r.mean() / r.std(ddof=1) * math.sqrt(12)
    assert bt.sharpe(r) == pytest.approx(expect)
    assert math.isnan(bt.sharpe(np.array([0.1, 0.1])))


def test_sharpe_ci_is_deterministic_and_brackets_a_clear_signal():
    rng = np.random.default_rng(1)
    r = 0.02 + 0.01 * rng.standard_normal(120)
    a, b = bt.sharpe_ci(r, 500, 7), bt.sharpe_ci(r, 500, 7)
    assert a == b and a[0] > 0
    noise = 0.05 * rng.standard_normal(120)
    lo, hi = bt.sharpe_ci(noise, 500, 7)
    assert lo < 0 < hi


def test_itf_regimes():
    assert COSTS.itf(D(2020, 6, 1), "epoch") == 0.0
    assert COSTS.itf(D(2021, 1, 15), "epoch") == 0.0
    assert COSTS.itf(D(2021, 1, 16), "epoch") == 0.002
    assert COSTS.itf(D(2010, 6, 1), "today") == 0.002
    with pytest.raises(ValueError):
        COSTS.itf(D(2022, 1, 1), "otro")


def test_costs_read_from_signed_preregistration():
    c = bt.CostSpec.from_preregistered(load_signed())
    assert c.bps_per_side == {"low": 10.0, "mid": 25.0, "high": 50.0}
    assert c.itf_from == D(2021, 1, 16) and c.itf_rate == 0.002
    assert set(c.regimes) == {"epoch", "today"}


def test_liquidity_filter_variants():
    day = pl.DataFrame(
        {"company_id": ["a", "b", "c"], "has_volume": [True, True, False],
         "traded_value_20": [5e6, 5e5, None]}
    )  # fmt: skip
    assert bt.eligible_names(day, "primary", 1e6)["company_id"].to_list() == ["a", "c"]
    assert bt.eligible_names(day, "strict", 1e6)["company_id"].to_list() == ["a"]
    assert bt.eligible_names(day, "no_filter", 1e6).height == 3


def test_liquidity_table_is_causal_and_flags_missing_volume():
    dates = [D(2020, 1, 1) + dt.timedelta(days=i) for i in range(30)]
    base = pl.DataFrame(
        {"company_id": "x", "date": dates, "close_split_adjusted": 10.0, "volume": 1000}
    )
    liq = bt.liquidity_table(base)
    assert liq["traded_value_20"][19] == pytest.approx(10_000.0)
    assert liq["has_volume"][:15].to_list() == [False] * 15  # ventana incompleta
    # cambiar el volumen futuro no altera el valor en t
    fut = base.with_columns(
        volume=pl.when(pl.col("date") > dates[24]).then(10**9).otherwise(pl.col("volume"))
    )
    assert bt.liquidity_table(fut)["traded_value_20"][24] == pytest.approx(10_000.0)
    # sin volumen (close_only): no filtrable
    nov = base.with_columns(volume=pl.lit(None, dtype=pl.Int64))
    assert not bt.liquidity_table(nov)["has_volume"].any()


def test_leakage_future_prices_and_signals_do_not_change_past_periods():
    ports, _, _ = toy_ports()
    base = [p.gross for p in ports["long_top"].periods]
    # alterar el precio de la ENTRADA 3 (posterior al periodo 1) no cambia el periodo 1
    global PX
    old = PX
    try:
        PX = {**PX, "D": (100.0, 120.0, 999.0)}
        alt, _, _ = toy_ports()
    finally:
        PX = old
    assert alt["long_top"].periods[0].gross == pytest.approx(base[0])
    # alterar la señal de la tercera fecha de decisión no cambia los periodos ya cerrados
    panel = toy_panel().with_columns(
        sig=pl.when(pl.col("date") == DECISIONS[2][0]).then(-pl.col("sig")).otherwise(pl.col("sig"))
    )
    alt2, _, _ = toy_ports(panel=panel)
    assert [p.gross for p in alt2["long_top"].periods] == pytest.approx(base)


def test_run_backtest_end_to_end_on_synthetic_labels_and_hash(tmp_path):
    ds, inter = make_inputs(tmp_path, signal=0.0015)
    cfg = small_config(tmp_path)
    cv8 = run(tmp_path, ds, inter, cfg)
    out1 = br.run_backtest_cv10(
        cv8, ds, inter, tmp_path / "exp10", universe="synth", n_boot=100, config_dir=cfg,
        now=dt.date(2026, 11, 29),
    )  # fmt: skip
    res = json.loads((out1 / "run.json").read_text(encoding="utf8"))
    assert res["meta"]["final_test_opened"] is False and res["meta"]["survivorship_bias"]
    text = (out1 / "informe.md").read_text(encoding="utf8")
    for tag in ("con sesgo de supervivencia", "supuesto", "no concluyente por diseño"):
        assert tag in text
    ridge = res["results"]["signals"]["pred_cs"]["long_top"]["costs"]
    assert set(ridge) == {f"{r}/{s}" for r in ("epoch", "today") for s in ("low", "mid", "high")}
    # más coste, menos Sharpe (mismas posiciones)
    assert ridge["epoch/low"]["sharpe"] >= ridge["epoch/high"]["sharpe"]
    assert ridge["today/mid"]["sharpe"] <= ridge["epoch/mid"]["sharpe"] + 1e-12
    # reejecutar da el mismo hash y las mismas cifras
    out2 = br.run_backtest_cv10(
        cv8, ds, inter, tmp_path / "exp10b", universe="synth", n_boot=100, config_dir=cfg,
        now=dt.date(2026, 11, 29),
    )  # fmt: skip
    assert out1.name == out2.name
    assert json.loads((out2 / "run.json").read_text())["results"] == res["results"]


def test_run_backtest_rejects_a_foreign_dataset(tmp_path):
    ds, inter = make_inputs(tmp_path, signal=0.0)
    cfg = small_config(tmp_path)
    cv8 = run(tmp_path, ds, inter, cfg)
    p2 = tmp_path / "other"
    p2.mkdir()
    ds2, inter2 = make_inputs(p2, signal=0.0, seed=9)
    with pytest.raises(br.InputMismatch):
        br.run_backtest_cv10(cv8, ds2, inter2, tmp_path / "e", universe="synth", config_dir=cfg)
