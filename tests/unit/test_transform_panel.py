import datetime as dt

import polars as pl

from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.transform.panel import (
    build_skeleton,
    horizon_calendar,
    membership_flag,
    sessions_table,
)

D = dt.date


def test_keep_immature_marks_tail_without_dropping_sessions():
    dates = [D(2024, 1, d) for d in (1, 2, 3, 4, 5, 8, 9, 10, 11, 12)]
    s = sessions_table(pl.DataFrame({"date": dates, "company_id": "a", "adj_close": 1.0}))
    full = horizon_calendar(s, 7, keep_immature=True)
    assert full.height == len(dates)
    mature = horizon_calendar(s, 7)
    assert full.filter(pl.col("label_available")).drop("label_available").equals(mature)
    tail = full.filter(~pl.col("label_available"))
    assert tail.height == 6  # entradas del 8 en adelante + la última sesión
    assert tail["entry_si"].null_count() == tail.height
    assert tail["label_end_date"].null_count() == tail.height


def test_membership_uses_half_open_interval_and_company_id():
    dates = pl.DataFrame({"si": [0, 1, 2, 3], "date": [D(2024, 1, d) for d in (1, 2, 3, 4)]})
    iv = pl.DataFrame(
        {
            "company_id": ["a", "b", "b"],
            "valid_from": [D(2024, 1, 2), D(2024, 1, 1), D(2024, 1, 4)],
            "valid_to": [D(2024, 1, 4), D(2024, 1, 3), None],
        },
        schema={"company_id": pl.String, "valid_from": pl.Date, "valid_to": pl.Date},
    )
    flags = membership_flag(dates, iv)
    got = {(r["company_id"], r["date"].day): r["in_universe"] for r in flags.iter_rows(named=True)}
    assert [got[("a", d)] for d in (1, 2, 3, 4)] == [False, True, True, False]
    # dos intervalos de b: reentra el día 4 (valid_from <= t) y sale el 3 (t < valid_to)
    assert [got[("b", d)] for d in (1, 2, 3, 4)] == [True, True, False, True]
    assert flags.height == 8  # una fila por (fecha, empresa), sin duplicados por intervalos


def test_skeleton_has_one_row_per_date_company_and_keeps_calendar_of_exchange():
    syn = make_synthetic(SyntheticSpec(n_companies=5, n_sessions=300))
    # una empresa sin precio un día: la sesión sigue en el calendario (unión de empresas)
    px = syn.prices.filter(~((pl.col("company_id") == "c00") & (pl.col("date") == D(2000, 2, 1))))
    s = sessions_table(px)
    assert D(2000, 2, 1) in s["date"].to_list()
    sk = build_skeleton(s, syn.intervals, 90, None)
    assert not sk.select(pl.struct("date", "company_id").is_duplicated().any()).item()
    assert sk.height == s.height * 5
    assert sk["in_universe"].all()
    assert (sk.filter(~pl.col("label_available"))["label_end_date"].is_null()).all()


def test_eligible_filter_restricts_in_universe_not_rows():
    syn = make_synthetic(SyntheticSpec(n_companies=4, n_sessions=200))
    s = sessions_table(syn.prices)
    elig = syn.prices.filter(pl.col("company_id") != "c01").select("company_id", "date")
    sk = build_skeleton(s, syn.intervals, 30, "weekly", eligible=elig)
    assert not sk.filter(pl.col("company_id") == "c01")["in_universe"].any()
    assert sk.filter(pl.col("company_id") == "c00")["in_universe"].all()
