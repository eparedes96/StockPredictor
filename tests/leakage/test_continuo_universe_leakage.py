import datetime as dt

import polars as pl

from stockpredictor.universe import continuo as co


def _prices(volume_after: int) -> pl.DataFrame:
    start = dt.date(2020, 1, 1)
    rows = []
    for i in range(150):
        d = start + dt.timedelta(days=i)
        vol = 1_000_000 if i < 100 else volume_after
        rows.append(
            {"company_id": "a", "date": d, "adj_close": 1.0, "close_raw": 1.0,
             "close_split_adjusted": 10.0, "volume": vol}
        )  # fmt: skip
    return pl.DataFrame(rows)


def test_changing_future_volume_does_not_change_past_eligibility() -> None:
    cutoff = dt.date(2020, 1, 1) + dt.timedelta(days=99)
    a = co.liquidity_eligible(_prices(1_000_000), dt.date(2020, 1, 1)).filter(
        pl.col("date") <= cutoff
    )
    b = co.liquidity_eligible(_prices(1), dt.date(2020, 1, 1)).filter(pl.col("date") <= cutoff)
    assert a.equals(b)
    assert a.height > 0
