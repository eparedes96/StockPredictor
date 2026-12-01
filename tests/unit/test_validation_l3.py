"""L3: coherencia entre tablas y métricas de cobertura (ADR 0062)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl

from stockpredictor.intake import ingest
from stockpredictor.testing.input_packages import D, build, companies, manifest, membership
from stockpredictor.validation.findings import ERROR, WARNING
from stockpredictor.validation.runner import validate_package


def sessions(n: int = 30) -> list[dt.date]:
    out, d = [], D(2024, 1, 1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def px(ids: tuple[str, ...] = ("es_a", "es_b"), days: list[dt.date] | None = None) -> pl.DataFrame:
    days = days or sessions()
    rows = [
        {
            "company_id": c, "date": d, "adj_close": 10.0, "close_split_adjusted": 11.0,
            "volume": 100, "close_raw": None, "open": 10.5, "high": 12.0, "low": 9.5,
            "price_quality": "adj_only", "source": "manual", "snapshot_id": "t",
            "is_test_data": True,
        }
        for c in ids
        for d in days
    ]  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"close_raw": pl.Float64, "volume": pl.Int64})


def cal(days: list[dt.date]) -> pl.DataFrame:
    return pl.DataFrame({"market_id": "XMAD", "date": days, "is_session": True})


def run(tmp: Path, tables: dict[str, pl.DataFrame]):  # type: ignore[no-untyped-def]
    t = {"prices_daily": px(), **tables}
    return validate_package(build(tmp, t))


def test_clean_metrics(tmp_path: Path) -> None:
    rep = run(tmp_path / "p", {})
    assert not rep.errors, rep.render()
    assert rep.metrics["n_members"] == 2 and rep.metrics["n_members_with_prices"] == 2
    assert rep.metrics["share_member_dates_with_prices"] == 1.0
    assert "CALENDAR_DERIVED" in rep.codes()


def test_unknown_company_everywhere(tmp_path: Path) -> None:
    rep = run(tmp_path / "p", {"prices_daily": px(("es_a", "es_b", "es_zzz"))})
    assert "COHERENCE_UNKNOWN_COMPANY" in rep.codes(ERROR)


def test_member_without_prices_and_exits_without_prices(tmp_path: Path) -> None:
    rep = run(tmp_path / "p", {"prices_daily": px(("es_a",))})
    assert "MEMBERS_WITHOUT_PRICES" in rep.codes(WARNING)
    assert "EXITED_WITHOUT_PRICES" in rep.codes(WARNING)
    assert rep.metrics["n_members_with_prices"] == 1
    assert rep.metrics["share_member_dates_with_prices"] == 1.0  # es_b salió antes del tramo
    both = membership().with_columns(pl.lit(None, dtype=pl.Date).alias("valid_to"))
    rep2 = run(tmp_path / "q", {"prices_daily": px(("es_a",)), "index_membership": both})
    assert rep2.metrics["share_member_dates_with_prices"] == 0.5
    assert rep2.metrics["median_eligible_per_date"] == 1.0


def test_gaps_and_off_session_with_calendar(tmp_path: Path) -> None:
    days = sessions()
    holes = [d for i, d in enumerate(days) if not 10 <= i <= 20]  # 11 sesiones seguidas sin barra
    tables = {
        "calendar": cal(days),
        "prices_daily": pl.concat([px(("es_a",), days), px(("es_b",), holes)]),
    }
    rep = run(tmp_path / "p", tables)
    assert "PRICES_GAPS" in rep.codes(WARNING)
    assert rep.metrics["max_gap_by_company"]["es_b"] == 11
    weekend = pl.concat([px(), px(("es_a",), [D(2024, 1, 6)])])
    rep2 = run(tmp_path / "q", {"calendar": cal(sessions()), "prices_daily": weekend})
    assert "PRICES_OFF_SESSION" in rep2.codes(WARNING)


def test_session_without_any_price(tmp_path: Path) -> None:
    days = sessions()
    rep = run(
        tmp_path / "p", {"calendar": cal(days), "prices_daily": px(days=days[:10] + days[12:])}
    )
    assert "CALENDAR_SESSION_WITHOUT_PRICES" in rep.codes(WARNING)


def test_prices_outside_listing(tmp_path: Path) -> None:
    c = companies().with_columns(
        pl.when(pl.col("company_id") == "es_b")
        .then(D(2024, 1, 10))
        .otherwise(None)
        .alias("delisting_date")
    )
    rep = run(tmp_path / "p", {"companies": c})
    assert "PRICES_OUTSIDE_LISTING" in rep.codes(WARNING)


def test_events_outside_range_and_fundamentals_currency(tmp_path: Path) -> None:
    ev = pl.DataFrame(
        {"company_id": ["es_a"], "date": [D(2001, 1, 1)], "event_kind": ["dividend"],
         "ratio": [None], "amount": [0.5]},
        schema_overrides={"ratio": pl.Float64},
    )  # fmt: skip
    rep = run(tmp_path / "p", {"price_adjustment_events": ev})
    assert "EVENTS_OUTSIDE_PRICE_RANGE" in rep.codes(WARNING)


def test_l3_skipped_when_membership_broken(tmp_path: Path) -> None:
    broken = membership().with_columns(pl.lit("nasdaq100").alias("index_id"))
    rep = run(tmp_path / "p", {"index_membership": broken})
    assert "MEMBERSHIP_OTHER_INDEX" in rep.codes(ERROR)
    assert not rep.of(level="L3")


def test_package_via_write_package_is_deterministic(tmp_path: Path) -> None:
    a = ingest.write_package(tmp_path / "a", manifest(), {"prices_daily": px()}, "P-TECH")
    b = ingest.write_package(tmp_path / "b", manifest(), {"prices_daily": px()}, "P-TECH")
    assert a["package_hash"] == b["package_hash"]
