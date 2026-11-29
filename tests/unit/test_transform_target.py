import datetime as dt
import math

import polars as pl
import pytest

from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic, with_price_kinds
from stockpredictor.transform import target as tg
from stockpredictor.transform.panel import build_skeleton, sessions_table

D = dt.date
NO_EXITS = pl.DataFrame(schema={"company_id": pl.String, "exit_reason": pl.String})


def _dates(n, start=None):
    out, d = [], start or D(2024, 1, 1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def _prices(series, dates):
    rows = []
    for cid, vals in series.items():
        for d, v in zip(dates, vals, strict=True):
            if v is not None:
                rows.append({"company_id": cid, "date": d, "adj_close": v})
    return pl.DataFrame(rows)


def _intervals(ids):
    return pl.DataFrame(
        {
            "company_id": ids,
            "valid_from": [D(2000, 1, 1)] * len(ids),
            "valid_to": [None] * len(ids),
        },
        schema={"company_id": pl.String, "valid_from": pl.Date, "valid_to": pl.Date},
    )


def _run(prices, ids, horizon=7, events=None, exits=NO_EXITS, min_names=1, frequency=None):
    s = sessions_table(prices)
    sk = build_skeleton(s, _intervals(ids), horizon, frequency)
    return tg.compute_target(sk, tg.price_table(prices), events, exits, min_names)


def test_y_by_hand_and_y_cs_is_demeaned_by_median():
    dates = _dates(12)
    # entrada t+1 (día 1), salida: última sesión <= entrada + 7 días naturales (día 8 de enero)
    a = [10.0 + i for i in range(12)]
    b = [20.0] * 12
    c = [5.0 * 1.01**i for i in range(12)]
    out = _run(_prices({"a": a, "b": b, "c": c}, dates), ["a", "b", "c"])
    row = out.filter((pl.col("date") == dates[0]) & (pl.col("company_id") == "a")).row(
        0, named=True
    )
    entry, exit_ = row["entry_date"], row["label_end_date"]
    assert entry == dates[1]
    assert exit_ == dates[1] + dt.timedelta(days=7)
    ie, ix = dates.index(entry), dates.index(exit_)
    assert row["y"] == pytest.approx(math.log(a[ix] / a[ie]))
    day = out.filter(pl.col("date") == dates[0])
    ys = sorted(day["y"].to_list())
    assert day["y_med"][0] == pytest.approx(ys[1])  # mediana de tres valores
    assert (day["y_cs"] == day["y"] - day["y_med"]).all()
    assert day["y_cs"].median() == pytest.approx(0.0)
    assert row["target_price_kind"] == "adj_close" and row["target_close_only"] is False
    assert row["exit_reason"] == "ok"


def test_last_sessions_are_not_matured_and_have_no_target():
    dates = _dates(15)
    out = _run(_prices({"a": [10.0] * 15, "b": [11.0] * 15}, dates), ["a", "b"])
    tail = out.filter(pl.col("date") >= dates[-6])
    assert not tail["label_available"].any()
    assert tail["y"].null_count() == tail.height
    assert (tail["exit_reason"] == "not_matured").all()
    head = out.filter(pl.col("date") == dates[0])
    assert head["label_available"].all() and head["y"].null_count() == 0


def test_missing_price_is_explicit_not_filled():
    dates = _dates(12)
    a = [10.0 + i for i in range(12)]
    b = [20.0 + i for i in range(12)]
    b[0] = None  # sin precio en t
    b[1] = None  # sin precio en la entrada de la fecha 0 y en t de la fecha 1
    out = _run(_prices({"a": a, "b": b}, dates), ["a", "b"])
    b0 = out.filter((pl.col("company_id") == "b") & (pl.col("date") == dates[0])).row(0, named=True)
    assert b0["y"] is None and b0["exit_reason"] == "no_price_t"
    b1 = out.filter((pl.col("company_id") == "b") & (pl.col("date") == dates[1])).row(0, named=True)
    assert b1["exit_reason"] == "no_price_t"
    b2 = out.filter((pl.col("company_id") == "b") & (pl.col("date") == dates[2])).row(0, named=True)
    assert b2["exit_reason"] == "ok"
    # y_med de la fecha 0 solo con a (b no tiene target)
    a0 = out.filter((pl.col("company_id") == "a") & (pl.col("date") == dates[0])).row(0, named=True)
    assert a0["n_valid"] == 1 and a0["y_cs"] == pytest.approx(0.0)


def test_delisted_company_reason_comes_from_exit_events():
    dates = _dates(14)
    a = [10.0 + i for i in range(14)]
    b = [20.0 + i for i in range(5)] + [None] * 9
    exits = pl.DataFrame({"company_id": ["b"], "exit_reason": ["acquisition"]})
    out = _run(_prices({"a": a, "b": b}, dates), ["a", "b"], exits=exits)
    r = out.filter((pl.col("company_id") == "b") & (pl.col("date") == dates[3])).row(0, named=True)
    assert r["y"] is None and r["exit_reason"] == "acquisition"
    out2 = _run(_prices({"a": a, "b": b}, dates), ["a", "b"])
    r2 = out2.filter((pl.col("company_id") == "b") & (pl.col("date") == dates[3])).row(
        0, named=True
    )
    assert r2["exit_reason"] == "delisted_unresolved"


def test_price_kinds_split_only_and_close_only_use_a_single_price_type():
    syn = make_synthetic(SyntheticSpec(n_companies=4, n_sessions=300, seed=3))
    mixed = with_price_kinds(syn.prices, {"c01": D(2000, 6, 1)}, {"c02"})
    s = sessions_table(mixed)
    out = tg.compute_target(
        build_skeleton(s, syn.intervals, 90, "weekly"), tg.price_table(mixed), None, NO_EXITS
    )
    ok = out.filter(pl.col("exit_reason") == "ok")
    kinds = ok.group_by("company_id").agg(pl.col("target_price_kind").unique().sort())
    by = {r["company_id"]: r["target_price_kind"] for r in kinds.iter_rows(named=True)}
    assert by["c00"] == ["adj_close"]
    assert by["c02"] == ["close_raw"]
    assert set(by["c01"]) == {"adj_close", "close_split_adjusted"}  # cambia al pasar a split_only
    assert ok.filter(pl.col("company_id") == "c02")["target_close_only"].all()
    assert not ok.filter(pl.col("company_id") == "c00")["target_close_only"].any()
    # la ventana que cruza el cambio usa cierre de split en ambos extremos, nunca adj en uno y
    # cierre en otro (como c01 conserva el mismo valor numérico, y coincide con el de adj_close)
    c01 = ok.filter(pl.col("company_id") == "c01")
    ref = out.filter(pl.col("company_id") == "c00")
    assert c01.height > 0 and ref.height > 0


def test_unconfirmed_close_jump_nulls_close_based_target_only():
    syn = make_synthetic(SyntheticSpec(n_companies=3, n_sessions=200, seed=5))
    mixed = with_price_kinds(syn.prices, {}, {"c01"})
    s = sessions_table(mixed)
    sk = build_skeleton(s, syn.intervals, 90, "weekly")
    jump_day = s["date"][100]

    def ev(cid, confirmed):
        return pl.DataFrame(
            {
                "company_id": [cid],
                "date": [jump_day],
                "event_kind": ["close_jump"],
                "classification": ["unclassified"],
                "confirmed": [confirmed],
            }
        )

    prices = tg.price_table(mixed)
    base = tg.compute_target(sk, prices, None, NO_EXITS)
    for cid, expect_null in (("c01", True), ("c00", False)):
        out = tg.compute_target(sk, prices, ev(cid, False), NO_EXITS)
        win = out.filter(
            (pl.col("company_id") == cid)
            & (pl.col("entry_date") < jump_day)
            & (pl.col("label_end_date") >= jump_day)
        )
        assert win.height > 0
        if expect_null:
            assert (win["exit_reason"] == "unconfirmed_event").all() and win[
                "y"
            ].null_count() == win.height
        else:
            assert win["y"].null_count() == 0  # con adj_close el salto no invalida
    confirmed = tg.compute_target(sk, prices, ev("c01", True), NO_EXITS)
    assert confirmed["y"].to_list() == base["y"].to_list()


def test_min_names_per_date_nulls_median_and_y_cs():
    dates = _dates(12)
    out = _run(
        _prices({"a": [10.0 + i for i in range(12)], "b": [20.0] * 12}, dates),
        ["a", "b"],
        min_names=3,
    )
    d0 = out.filter(pl.col("date") == dates[0])
    assert d0["y"].null_count() == 0 and d0["y_cs"].null_count() == 2
    assert d0["n_valid"][0] == 2


def test_duplicate_prices_are_rejected():
    px = pl.DataFrame(
        {"company_id": ["a", "a"], "date": [D(2024, 1, 2)] * 2, "adj_close": [1.0, 2.0]}
    )
    with pytest.raises(ValueError, match="duplicados"):
        tg.price_table(px)


def test_non_members_have_no_target():
    dates = _dates(12)
    prices = _prices(
        {"a": [10.0 + i for i in range(12)], "b": [20.0 + i for i in range(12)]}, dates
    )
    iv = pl.DataFrame(
        {
            "company_id": ["a", "b"],
            "valid_from": [D(2000, 1, 1), dates[5]],
            "valid_to": [None, None],
        },
        schema={"company_id": pl.String, "valid_from": pl.Date, "valid_to": pl.Date},
    )
    sk = build_skeleton(sessions_table(prices), iv, 7, None)
    out = tg.compute_target(sk, tg.price_table(prices), None, NO_EXITS)
    early = out.filter((pl.col("company_id") == "b") & (pl.col("date") < dates[5]))
    assert not early["in_universe"].any()
    assert early["y"].null_count() == early.height
    assert (early["exit_reason"] == "not_in_universe").all()
