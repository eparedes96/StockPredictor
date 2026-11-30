"""MH-4: máximo-t conjunto, contrastes efectivos y control de hashes."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pytest

from stockpredictor.evaluation import horizon_curve as hc
from stockpredictor.training import mh4
from stockpredictor.training import run as tr


def test_max_t_adjusted_p_not_below_unadjusted() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(0.0, 0.3, size=(200, 4))
    x[:, 0] += 0.15  # una columna con efecto real
    r = hc.max_t_bootstrap(x, 6, 500, 7)
    assert np.all(r["p_adj"] >= r["p_unadj"] - 1e-12)
    assert r["p_adj"][0] < 0.05
    assert np.all(r["p_adj"][1:] > 0.05)


def test_se_floor_makes_p_larger() -> None:
    rng = np.random.default_rng(2)
    x = rng.normal(0.05, 0.3, size=(150, 3))
    a = hc.max_t_bootstrap(x, 6, 500, 3)
    b = hc.max_t_bootstrap(x, 6, 500, 3, se_floor=np.array([0.2, 0.0, 0.0]))
    assert a["se"][0] < 0.2
    assert b["se"][0] == pytest.approx(0.2)


def test_no_future_months_needed_with_nan_columns() -> None:
    x = np.random.default_rng(3).normal(size=(60, 2))
    x[:20, 1] = np.nan
    r = hc.max_t_bootstrap(x, 4, 200, 1)
    assert np.isfinite(r["p_adj"]).all()


def test_effective_tests_bounds() -> None:
    assert hc.effective_tests(np.eye(4)) == pytest.approx(4.0)
    assert hc.effective_tests(np.ones((4, 4))) == pytest.approx(1.0)


def _ledger(path: Path, rows: list[tuple[int, str]]) -> None:
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=tr.TRIALS_HEADER)
        w.writeheader()
        for h, c in rows:
            w.writerow(
                {"date": "2026-11-30", "universe_id": "ibex35", "horizon_days": h, "config_hash": c}
            )


def test_budget_blocks_new_hash_at_confirmatory(tmp_path: Path) -> None:
    led = tmp_path / "t.csv"
    _ledger(led, [(90, "a")])
    with pytest.raises(tr.TrialBudgetExceeded):
        mh4.budget_check([{"horizon": 90, "hash": "zzz"}], led, "ibex35", mh4.CONFIG_DIR)
    ok = mh4.budget_check([{"horizon": 90, "hash": "a"}], led, "ibex35", mh4.CONFIG_DIR)
    assert ok[0]["new"] is False


def test_budget_allows_new_hash_at_exploratory_until_cap(tmp_path: Path) -> None:
    led = tmp_path / "t.csv"
    _ledger(led, [(30, f"h{i}") for i in range(3)])
    assert mh4.budget_check([{"horizon": 30, "hash": "n"}], led, "ibex35", mh4.CONFIG_DIR)[0]["new"]
    _ledger(led, [(30, f"h{i}") for i in range(4)])
    with pytest.raises(tr.TrialBudgetExceeded):
        mh4.budget_check([{"horizon": 30, "hash": "n"}], led, "ibex35", mh4.CONFIG_DIR)
