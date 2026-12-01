"""L4: point-in-time, saltos, verificación y sonda de fuga (ADR 0062)."""

from __future__ import annotations

import datetime as dt
import random
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.features import technical
from stockpredictor.testing.input_packages import D, build, fundamentals, manifest
from stockpredictor.validation.findings import ERROR, INFO, WARNING
from stockpredictor.validation.runner import validate_package


def bdays(n: int, start: dt.date | None = None) -> list[dt.date]:
    out, d = [], start or D(2020, 1, 1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def walk(ids: tuple[str, ...] = ("es_a", "es_b"), n: int = 450, seed: int = 1) -> pl.DataFrame:
    rng = random.Random(seed)
    rows = []
    for c in ids:
        p = 10.0
        for d in bdays(n):
            p *= 1 + rng.gauss(0, 0.01)
            rows.append(
                {
                    "company_id": c, "date": d, "adj_close": p, "close_split_adjusted": p * 1.1,
                    "volume": 1000, "close_raw": None, "open": p, "high": p * 1.2, "low": p * 0.8,
                    "price_quality": "adj_only", "source": "manual", "snapshot_id": "t",
                    "is_test_data": True,
                }
            )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"close_raw": pl.Float64, "volume": pl.Int64})


def run(tmp: Path, tables: dict[str, pl.DataFrame], probe: bool = False, profile: str = "P-TECH"):  # type: ignore[no-untyped-def]
    t = {"prices_daily": walk(), **tables}
    return validate_package(build(tmp, t, profile), run_probe=probe)


def filings(n: int = 10, delay: int | None = 50, **over: object) -> pl.DataFrame:
    rows = []
    for i in range(n):
        end = D(2015 + i // 2, 6 if i % 2 else 12, 30 if i % 2 else 31)
        d = delay if delay is not None else 20 + 7 * i
        rows.append(fundamentals(period_end=end, available_at=end + dt.timedelta(days=d), **over))
    return pl.concat(rows)


def test_clean_package_with_probe(tmp_path: Path) -> None:
    rep = run(tmp_path / "p", {}, probe=True)
    assert not rep.errors, rep.render()
    assert "PROBE_OK" in rep.codes(INFO)
    assert rep.metrics["n_unexplained_jumps"] == 0


def test_constant_delay_and_versions_label(tmp_path: Path) -> None:
    rep = run(tmp_path / "p", {"fundamentals_reported": filings(delay=50)}, profile="P-FUND")
    assert "PIT_CONSTANT_DELAY" in rep.codes(WARNING)
    assert "PIT_NO_VERSIONS" in rep.codes(WARNING)
    ok = run(tmp_path / "q", {"fundamentals_reported": filings(delay=None)}, profile="P-FUND")
    assert "PIT_CONSTANT_DELAY" not in ok.codes()
    assert 20 <= ok.metrics["delay_median"] <= 60


def test_restatement_clears_version_label(tmp_path: Path) -> None:
    base = filings(delay=None)
    end = base["period_end"][0]
    restated = fundamentals(
        period_end=end, version=1, available_at=D(2020, 1, 5), is_restated=True,
        value=120.0, first_release_value=100.0,
    )  # fmt: skip
    rep = run(
        tmp_path / "p", {"fundamentals_reported": pl.concat([base, restated])}, profile="P-FUND"
    )
    assert not rep.errors, rep.render()
    assert "PIT_NO_VERSIONS" not in rep.codes()
    assert rep.metrics["has_pit_versions"] and rep.metrics["has_first_release_value"]


def test_provenance_contradiction_and_estimated_label(tmp_path: Path) -> None:
    f = filings(delay=None, available_at_estimated=True)
    rep = run(tmp_path / "p", {"fundamentals_reported": f}, profile="P-FUND")  # manifiesto: source
    assert "PROVENANCE_CONTRADICTION" in rep.codes(ERROR)
    assert "DATES_ESTIMATED_LABEL" in rep.codes(INFO)
    assert rep.metrics["share_available_at_estimated"] == 1.0


def test_same_date_for_many_periods(tmp_path: Path) -> None:
    f = pl.concat(
        [
            fundamentals(period_end=D(2015 + i, 12, 31), available_at=D(2026, 11, 30))
            for i in range(4)
        ]
    )
    rep = run(tmp_path / "p", {"fundamentals_reported": f}, profile="P-FUND")
    assert "PIT_SAME_DATE_MANY_PERIODS" in rep.codes(WARNING)


def _jump(px: pl.DataFrame) -> pl.DataFrame:
    cut = bdays(450)[200]
    return px.with_columns(
        pl.when((pl.col("company_id") == "es_a") & (pl.col("date") >= cut))
        .then(pl.col("close_split_adjusted") * 0.1)
        .otherwise(pl.col("close_split_adjusted"))
        .alias("close_split_adjusted"),
        pl.when((pl.col("company_id") == "es_a") & (pl.col("date") >= cut))
        .then(pl.col("adj_close") * 0.1)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close"),
    )


def _events(kind: str, day: dt.date, cid: str = "es_a") -> pl.DataFrame:
    return pl.DataFrame(
        {"company_id": [cid], "date": [day], "event_kind": [kind],
         "ratio": [10.0 if kind == "split" else None],
         "amount": [0.3 if kind == "dividend" else None]},
        schema_overrides={"ratio": pl.Float64, "amount": pl.Float64},
    )  # fmt: skip


def test_jump_unexplained_vs_declared_split(tmp_path: Path) -> None:
    px = _jump(walk())
    rep = run(tmp_path / "p", {"prices_daily": px})
    assert "PRICE_JUMP_UNEXPLAINED" in rep.codes(WARNING)
    assert "PRICE_NO_EVENTS_TABLE" in rep.codes(INFO)
    rep2 = run(
        tmp_path / "q",
        {"prices_daily": px, "price_adjustment_events": _events("split", bdays(450)[200])},
    )
    assert "PRICE_JUMP_UNEXPLAINED" not in rep2.codes()


def test_ratio_step_without_event(tmp_path: Path) -> None:
    cut = bdays(450)[100]
    px = walk().with_columns(
        pl.when((pl.col("company_id") == "es_b") & (pl.col("date") >= cut))
        .then(pl.col("adj_close") * 0.97)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close")
    )
    rep = run(
        tmp_path / "p",
        {"prices_daily": px, "price_adjustment_events": _events("dividend", bdays(450)[10])},
    )
    assert "PRICE_RATIO_STEP_NO_EVENT" in rep.codes(WARNING)
    ok = run(
        tmp_path / "q",
        {"prices_daily": px, "price_adjustment_events": _events("dividend", cut, "es_b")},
    )
    assert ok.metrics["n_ratio_steps_without_event"] == 0


def test_flat_run(tmp_path: Path) -> None:
    lo, hi = bdays(450)[100], bdays(450)[130]
    px = walk().with_columns(
        pl.when((pl.col("company_id") == "es_a") & (pl.col("date") >= lo) & (pl.col("date") <= hi))
        .then(pl.lit(10.0))
        .otherwise(pl.col("adj_close"))
        .alias("adj_close")
    )
    assert "PRICE_FLAT_RUN" in run(tmp_path / "p", {"prices_daily": px}).codes(WARNING)


def _vp(
    kind: str, value: float | None, date_value: dt.date | None, day: dt.date, cid: str = "es_a"
) -> pl.DataFrame:
    return pl.DataFrame(
        {"kind": [kind], "company_id": [cid], "date": [day], "value": [value],
         "date_value": [date_value],
         "source": ["bolsa"]},
        schema_overrides={"value": pl.Float64, "date_value": pl.Date},
    )  # fmt: skip


def test_verification_points_close_raw(tmp_path: Path) -> None:
    day = bdays(450)[50]
    px = walk().with_columns(
        pl.when(pl.col("date") == day)
        .then(pl.col("close_split_adjusted"))
        .otherwise(None)
        .alias("close_raw")
    )
    true_close = px.filter((pl.col("company_id") == "es_a") & (pl.col("date") == day))["close_raw"][
        0
    ]
    good = run(
        tmp_path / "p",
        {"prices_daily": px, "verification_points": _vp("close_raw", true_close, None, day)},
    )
    assert good.metrics["n_verified_close_raw"] == 1 and not good.errors, good.render()
    bad = run(
        tmp_path / "q",
        {"prices_daily": px, "verification_points": _vp("close_raw", true_close * 1.1, None, day)},
    )
    assert "VERIFY_CLOSE_MISMATCH" in bad.codes(ERROR)


def test_verification_points_available_at(tmp_path: Path) -> None:
    f = filings(delay=None)
    end = f["period_end"][0]
    real = f["available_at"][0]
    ok = run(
        tmp_path / "p",
        {"fundamentals_reported": f, "verification_points": _vp("available_at", None, real, end)},
        profile="P-FUND",
    )
    assert ok.metrics["n_verified_available_at"] == 1
    bad = run(
        tmp_path / "q",
        {
            "fundamentals_reported": f,
            "verification_points": _vp("available_at", None, real + dt.timedelta(days=9), end),
        },
        profile="P-FUND",
    )
    assert "VERIFY_AVAILABLE_AT_MISMATCH" in bad.codes(ERROR)


def test_test_data_in_real_package(tmp_path: Path) -> None:
    from stockpredictor.intake import ingest
    from stockpredictor.testing.input_packages import companies, membership

    m = {**manifest(), "is_test_data": False}
    ingest.write_package(
        tmp_path / "p",
        m,
        {"index_membership": membership(), "companies": companies(), "prices_daily": walk()},
        "P-TECH",
    )
    rep = validate_package(tmp_path / "p", run_probe=False)
    assert "TEST_DATA_IN_REAL_PACKAGE" in rep.codes(ERROR)


def test_probe_detects_leaking_features(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = technical.feature_table

    def leaky(prices: pl.DataFrame, sessions: pl.DataFrame, *a, **k):  # type: ignore[no-untyped-def]
        out = real(prices, sessions, *a, **k)
        last = prices["adj_close"].tail(1).item()  # usa el último precio de la tabla (futuro)
        return out.with_columns((pl.col(out.columns[-1]) + last).alias(out.columns[-1]))

    monkeypatch.setattr(technical, "feature_table", leaky)
    rep = run(tmp_path / "p", {}, probe=True)
    assert "PROBE_FEATURE_LEAKAGE" in rep.codes(ERROR)


def test_probe_skipped_on_short_history(tmp_path: Path) -> None:
    rep = run(tmp_path / "p", {"prices_daily": walk(n=100)}, probe=True)
    assert "PROBE_SKIPPED" in rep.codes(INFO)
