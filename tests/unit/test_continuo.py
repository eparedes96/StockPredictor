import datetime as dt

import polars as pl

from stockpredictor.evaluation import continuo


def _prices() -> pl.DataFrame:
    days = [dt.date(2020, 1, 1) + dt.timedelta(days=i) for i in range(100)]
    rows = []
    for cid, last, vol in (("a", 99, 1_000_000), ("b", 40, 10)):
        for i in range(last + 1):
            rows.append(
                {"company_id": cid, "ticker": cid, "date": days[i], "adj_close": 1.0,
                 "close_split_adjusted": 10.0, "volume": vol}
            )  # fmt: skip
    return pl.DataFrame(rows)


def test_listing_intervals_open_for_current_and_closed_for_delisted() -> None:
    iv = continuo.listing_intervals(_prices()).sort("company_id")
    a, b = iv.row(0, named=True), iv.row(1, named=True)
    assert a["valid_to"] is None
    assert b["valid_to"] == dt.date(2020, 1, 1) + dt.timedelta(days=41)


def test_liquidity_uses_only_past_and_threshold() -> None:
    el = continuo.liquidity_eligible(_prices(), dt.date(2020, 1, 1), threshold=1_000_000.0)
    assert set(el["company_id"]) == {"a"}
    # 48 observaciones mínimas: la primera fecha elegible es la 48.ª sesión
    assert el["date"].min() == dt.date(2020, 1, 1) + dt.timedelta(days=47)
