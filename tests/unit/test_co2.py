import csv
import datetime as dt
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.training import co2
from stockpredictor.training import run as tr
from stockpredictor.universe import continuo as co


def _days(n: int) -> list[dt.date]:
    return [dt.date(2020, 1, 1) + dt.timedelta(days=i) for i in range(n)]


def test_eligibility_intervals_match_per_session_eligibility() -> None:
    days = _days(10)
    el = pl.DataFrame(
        {
            "company_id": ["a"] * 3 + ["a"] * 2 + ["b"] * 10,
            "date": days[0:3] + days[5:7] + days,
        }
    )
    iv = co.eligibility_intervals(el, days)
    a = iv.filter(pl.col("company_id") == "a").sort("valid_from")
    assert a["valid_from"].to_list() == [days[0], days[5]]
    assert a["valid_to"].to_list() == [days[3], days[7]]
    (b,) = iv.filter(pl.col("company_id") == "b").to_dicts()
    assert b["valid_from"] == days[0] and b["valid_to"] is None  # llega a la última sesión
    # equivalencia: t elegible <=> t dentro de algún intervalo
    for cid in ("a", "b"):
        want = set(el.filter(pl.col("company_id") == cid)["date"])
        got = {
            d
            for d in days
            for r in iv.filter(pl.col("company_id") == cid).to_dicts()
            if r["valid_from"] <= d and (r["valid_to"] is None or d < r["valid_to"])
        }
        assert got == want


def _ledger(path: Path, rows: list[tuple[str, int, str, str]]) -> None:
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=tr.TRIALS_HEADER)
        w.writeheader()
        for universe, h, chash, run_dir in rows:
            w.writerow(
                {k: "" for k in tr.TRIALS_HEADER}
                | {
                    "universe_id": universe,
                    "horizon_days": h,
                    "config_hash": chash,
                    "run_dir": run_dir,
                }
            )


def test_budget_counts_hashes_across_universes(tmp_path: Path) -> None:
    ledger = tmp_path / "trials_log.csv"
    _ledger(ledger, [("ibex35", 90, f"h{i}", "fs5_x") for i in range(7)])
    (c,) = co2.budget_check([{"horizon": 90, "hash": "nuevo"}], ledger)
    assert c["new"] and c["spent"] == 7 and c["cap"] == 10  # el universo nuevo suma al acumulado


def test_budget_refuses_over_cap_across_universes(tmp_path: Path) -> None:
    ledger = tmp_path / "trials_log.csv"
    _ledger(ledger, [("ibex35", 90, f"h{i}", "fs5_x") for i in range(10)])
    with pytest.raises(tr.TrialBudgetExceeded):
        co2.budget_check([{"horizon": 90, "hash": "nuevo"}], ledger)


def test_budget_known_hash_is_free(tmp_path: Path) -> None:
    ledger = tmp_path / "trials_log.csv"
    _ledger(ledger, [("ibex35", 90, f"h{i}", "fs5_x") for i in range(10)])
    (c,) = co2.budget_check([{"horizon": 90, "hash": "h3"}], ledger)
    assert not c["new"]
