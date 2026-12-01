"""MH-3: calendario espaciado, break-even a mano y ausencia de fugas."""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation import mh3

D = dt.date
COSTS = bt.CostSpec(
    bps_per_side={"low": 10.0, "mid": 25.0, "high": 50.0},
    regimes=("epoch", "today"),
    itf_rate=0.002,
    itf_from=D(2021, 1, 16),
)


def _panel(entries: list[dt.date]) -> pl.DataFrame:
    rows = [{"date": e - dt.timedelta(days=1), "entry_date": e, "company_id": "A"} for e in entries]
    return pl.DataFrame(rows)


def test_spaced_schedule_keeps_dates_at_least_n_days_apart():
    entries = [D(2020, 1, 1) + dt.timedelta(days=7 * i) for i in range(30)]
    s = mh3.spaced_schedule(_panel(entries), 30)
    gaps = [(b - a).days for a, b in zip(s["entry_date"], s["next_entry_date"], strict=True)]
    assert all(g >= 30 for g in gaps) and max(gaps) < 30 + 7
    assert s["next_entry_date"].null_count() == 0  # el último, sin tenencia, se descarta


def test_spaced_schedule_is_causal_future_dates_do_not_change_past():
    entries = [D(2020, 1, 1) + dt.timedelta(days=7 * i) for i in range(40)]
    a = mh3.spaced_schedule(_panel(entries[:30]), 90)
    b = mh3.spaced_schedule(_panel(entries), 90)
    assert b.head(a.height - 1)["date"].to_list() == a.head(a.height - 1)["date"].to_list()


def test_breakeven_hand_computed():
    gross = np.array([0.02, 0.04])  # media 0,03
    traded = np.array([1.0, 1.0])
    buys = np.array([0.5, 0.5])
    # sin ITF: 0,03 / (1e-4 * 1) = 300 pb
    assert mh3.breakeven_bps(gross, traded, buys, np.zeros(2)) == pytest.approx(300.0)
    # ITF 0,2 %: (0,03 - 0,002*0,5) / 1e-4 = 290 pb
    assert mh3.breakeven_bps(gross, traded, buys, np.full(2, 0.002)) == pytest.approx(290.0)
    assert mh3.breakeven_bps(-gross, traded, buys, np.zeros(2)) == 0.0
    assert mh3.breakeven_bps(gross, np.zeros(2), buys * 0, np.zeros(2)) == float("inf")


def _port(scheme: str, gross: list[float], traded: list[float], buys: list[float]) -> bt.Portfolio:
    ps = [
        bt.PeriodRecord(D(2022, 1, 1), D(2022, 1, 2) + dt.timedelta(days=90 * i), g, t, b, 5, 0)
        for i, (g, t, b) in enumerate(zip(gross, traded, buys, strict=True))
    ]
    return bt.Portfolio(scheme, ps)


def test_summarize_net_excess_matches_break_even():
    top = _port("long_top", [0.03, 0.05, 0.04], [1.0, 0.8, 0.8], [0.5, 0.4, 0.4])
    ref = _port("equal_weight", [0.01, 0.02, 0.015], [1.0, 0.1, 0.1], [0.5, 0.05, 0.05])
    s = mh3.summarize(top, ref, COSTS, holds_days=90.0)
    assert s["n_periods"] == 3
    # al coste de equilibrio la ventaja neta media es 0 (sin ITF)
    be = s["breakeven_vs_ref_bps/none"]
    exc = np.array([0.03, 0.05, 0.04]) - np.array([0.01, 0.02, 0.015])
    dtr = np.array([1.0, 0.8, 0.8]) - np.array([1.0, 0.1, 0.1])
    assert np.mean(exc - be * 1e-4 * dtr) == pytest.approx(0.0, abs=1e-12)
    # rotación estacionaria: sin la compra inicial
    assert s["turnover_oneway_per_rebalance"] == pytest.approx(0.4)
    # ITF de hoy en todas las compras: menor break-even que sin ITF
    assert s["breakeven_vs_ref_bps/today"] < be
