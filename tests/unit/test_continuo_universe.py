import datetime as dt

import polars as pl

from stockpredictor.universe import continuo as co


def _prices() -> pl.DataFrame:
    days = [dt.date(2020, 1, 1) + dt.timedelta(days=i) for i in range(120)]
    rows = []
    for cid, last, vol in (("a", 119, 1_000_000), ("b", 60, 10), ("c", 119, None)):
        for i in range(last + 1):
            rows.append(
                {"company_id": cid, "date": days[i], "adj_close": 1.0, "close_raw": 1.0,
                 "close_split_adjusted": 10.0, "volume": vol}
            )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"volume": pl.Int64})


def test_config_matches_module_constants() -> None:
    cfg = co.load_config()
    rule = co.rule_from_config(cfg)
    assert (rule.window, rule.min_obs, rule.threshold_eur) == (
        co.LIQUIDITY_WINDOW,
        co.LIQUIDITY_MIN_OBS,
        co.LIQUIDITY_THRESHOLD_EUR,
    )
    assert "reforzado" in cfg["survivorship_label"]
    assert cfg["liquidity"]["no_volume_policy"] == "not_eligible"


def test_no_volume_is_never_eligible_and_illiquid_excluded() -> None:
    el = co.liquidity_eligible(_prices(), dt.date(2020, 1, 1))
    assert set(el["company_id"]) == {"a"}


def test_exits_by_year_counts_ended_series() -> None:
    ex = co.exits_by_year(_prices())
    assert ex["exits_with_price"].sum() == 1  # solo "b" termina antes del final


def test_issuer_bias_dedups_nif_and_counts_departed() -> None:
    iss = pl.DataFrame(
        {
            "issuer_id": ["1", "1", "2", "3", "4"],
            "category": ["equity_candidate"] * 4 + ["non_equity_vehicle"],
            "yahoo_symbol": ["X.MC", "", "", "", ""],
            "bolsamania_prices": ["", "", "yes", "", ""],
            "ipp_status": ["", "", "ABSORBED", "LIQUIDATION", ""],
        }
    )
    b = co.issuer_bias(iss)
    assert b["equity_candidates"] == 3
    assert b["departed_total"] == 2
    assert b["departed_with_bolsamania_only"] == 1
    assert b["departed_without_price"] == 1
    assert b["departed_without_price_pct"] == 50.0
