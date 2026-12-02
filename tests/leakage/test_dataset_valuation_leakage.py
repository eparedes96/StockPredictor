"""Anti-fuga de la tabla de valoraciones del dataset (ADR 0065): cambiar datos posteriores a un
corte no altera las filas anteriores (acciones, splits, dividendos, cierres y fundamentales)."""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from stockpredictor.dataset import valuation as dva
from stockpredictor.interim import fundamentals_from_package as ffp
from stockpredictor.interim import valuation_from_package as vfp
from stockpredictor.testing.input_packages import val_package
from stockpredictor.transform import fundamentals as fu
from stockpredictor.transform import valuation as tv

CUT = dt.date(2008, 6, 30)


@pytest.fixture(scope="module")
def inputs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, pl.DataFrame]:
    tmp = tmp_path_factory.mktemp("leak")
    pkg = val_package(tmp / "p")
    shares, close, _ = vfp.read_interim(vfp.import_valuation(pkg, tmp / "v"))
    fdir = ffp.import_fundamentals(pkg, tmp / "f")
    return {
        "reported": pl.read_parquet(fdir / ffp.REPORTED_FILE),
        "shares": shares,
        "close": close,
        "px": pl.read_parquet(pkg / "prices_daily.parquet"),
        "events": pl.read_parquet(pkg / "price_adjustment_events.parquet"),
    }


def _build(d: dict[str, pl.DataFrame]) -> pl.DataFrame:
    px = d["px"]
    sessions = sorted(px["date"].unique().to_list())
    weekly = [s for s in sessions[300::5] if s <= CUT]
    keys = px.filter(pl.col("date").is_in(weekly)).select("company_id", "date")
    return dva.build_table(
        keys, d["reported"], d["shares"], d["close"], px, d["events"], sessions, {"es_05"},
        fu.load_params(allow_test_data=True), tv.load_params(allow_test_data=True), 5,
    ).sort("company_id", "date")  # fmt: skip


def test_future_data_does_not_change_past_valuations(inputs: dict[str, pl.DataFrame]) -> None:
    base = _build(inputs)
    assert base.height > 200 and base["price_to_earnings"].drop_nulls().len() > 20
    fut = dt.date(2008, 7, 1)
    ev = inputs["events"]
    ids = ev["company_id"].unique().to_list()
    fake = pl.DataFrame(
        {
            "company_id": ids, "date": [fut + dt.timedelta(days=30)] * len(ids),
            "event_kind": ["split"] * len(ids), "ratio": [10.0] * len(ids),
            "amount": [None] * len(ids),
        },
        schema_overrides={"ratio": pl.Float64, "amount": pl.Float64},
    )  # fmt: skip
    divs = fake.with_columns(
        pl.lit("dividend").alias("event_kind"), pl.lit(None, dtype=pl.Float64).alias("ratio"),
        pl.lit(99.0).alias("amount"),
    ).with_columns(pl.col("date") - dt.timedelta(days=10))  # fmt: skip
    changed = {
        **inputs,
        "events": pl.concat([ev, fake.select(ev.columns), divs.select(ev.columns)]),
        "close": inputs["close"].with_columns(
            pl.when(pl.col("date") > CUT)
            .then(pl.col("close_raw") * 7)
            .otherwise(pl.col("close_raw"))
            .alias("close_raw")
        ),
        "shares": pl.concat(
            [
                inputs["shares"],
                inputs["shares"]
                .with_columns(
                    (pl.col("shares") * 5).alias("shares"),
                    (pl.col("available_at").max() + dt.timedelta(days=400)).alias("available_at"),
                )
                .filter(pl.col("available_at") > CUT),
            ]
        ),
        "reported": inputs["reported"].with_columns(
            pl.when(pl.col("available_at") > CUT)
            .then(pl.col("value") * 3)
            .otherwise(pl.col("value"))
            .alias("value")
        ),
    }
    assert _build(changed).equals(base)
