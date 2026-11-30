import datetime as dt

import polars as pl
import pytest

from stockpredictor.dataset import assemble as a
from stockpredictor.quality import dataset_schemas as ds
from stockpredictor.quality.schemas import DataContractError
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic, with_price_kinds

FROM = dt.date(2000, 1, 1)


def _inputs(n_companies=14, n_sessions=800, split_only=None, close_only=None, seed=3):
    syn = make_synthetic(SyntheticSpec(n_companies=n_companies, n_sessions=n_sessions, seed=seed))
    px = with_price_kinds(syn.prices, split_only or {}, close_only or set()).with_columns(
        pl.when(pl.col("adj_close").is_not_null())
        .then(pl.lit("adj_only"))
        .when(pl.col("close_split_adjusted").is_not_null())
        .then(pl.lit("split_only"))
        .otherwise(pl.lit("close_only"))
        .alias("price_quality"),
        pl.lit(False).alias("is_test_data"),
    )
    return px, syn.intervals


def _build(px, iv, h=90, freq="weekly", min_el=10, **kw):
    return a.assemble(px, iv, FROM, h, freq, min_el, **kw)


def test_rows_are_members_on_calendar_decision_dates_and_contract_holds():
    px, iv = _inputs()
    df = _build(px, iv)
    sessions = set(px["date"].unique().to_list())
    assert set(df["date"].unique().to_list()) <= sessions
    # una fecha de decisión por semana ISO
    wk = (
        df.select("date")
        .unique()
        .with_columns(k=pl.col("date").dt.iso_year() * 100 + pl.col("date").dt.week())
    )
    assert wk["k"].n_unique() == wk.height
    assert df.select(pl.struct("company_id", "date").is_duplicated().any()).item() is False
    ds.validate_dataset(df)


def test_monthly_has_fewer_dates_than_weekly():
    px, iv = _inputs()
    assert _build(px, iv, freq="monthly")["date"].n_unique() < _build(px, iv)["date"].n_unique()


def test_masks_follow_definitions_by_hand():
    px, iv = _inputs()
    df = _build(px, iv)
    imm = df.filter(~pl.col("label_available"))
    assert imm.height > 0 and not imm["usable"].any() and imm["y"].is_null().all()
    u = df.filter(pl.col("usable"))
    assert u["y_cs"].is_not_null().all() and u["has_all_features"].all() and u["date_ok"].all()
    # rango por fecha dentro de [-0,5, 0,5], extremos presentes
    d0 = u["date"][0]
    r = u.filter(pl.col("date") == d0)["ret_21d_rank"]
    assert r.min() == pytest.approx(-0.5) and r.max() == pytest.approx(0.5)
    # y_cs = y - mediana de la fecha
    g = u.group_by("date").agg(pl.col("y").median().alias("m"), pl.col("y_med").first())
    assert (g["m"] - g["y_med"]).abs().max() < 1e-12


def test_min_eligible_masks_thin_dates():
    px, iv = _inputs(n_companies=8)
    df = _build(px, iv, min_el=10)
    assert not df["usable"].any() and not df["date_ok"].any()


def test_split_only_and_close_only_rows_have_no_features_and_are_flagged():
    px, iv = _inputs(n_companies=16, split_only={"c00": dt.date(2001, 6, 1)}, close_only={"c01"})
    df = _build(px, iv)
    c1 = df.filter(pl.col("company_id") == "c01")
    assert c1["price_quality"].unique().to_list() == ["close_only"]
    assert not c1["has_all_features"].any() and not c1["usable"].any()
    c0 = df.filter((pl.col("company_id") == "c00") & (pl.col("date") > dt.date(2001, 9, 1)))
    assert c0["price_quality"].unique().to_list() == ["split_only"] and not c0["usable"].any()
    adj_only = df.filter(pl.col("usable_adj_only"))
    assert not adj_only["target_close_only"].fill_null(False).any()


def test_test_data_is_not_assembled_as_real():
    px, iv = _inputs()
    bad = px.with_columns(pl.lit(True).alias("is_test_data"))
    with pytest.raises(a.DatasetError):
        _build(bad, iv)
    _build(bad, iv, allow_test_data=True)


def test_contract_rejects_bad_tables():
    px, iv = _inputs()
    df = _build(px, iv)
    with pytest.raises(DataContractError):
        ds.validate_dataset(df.with_columns(pl.col("y_cs") + 1.0))
    with pytest.raises(DataContractError):
        ds.validate_dataset(df.with_columns(pl.lit(2.0).alias("ret_21d_rank")))
    with pytest.raises(DataContractError):
        ds.validate_dataset(df.with_columns(pl.col("usable") | ~pl.col("usable")))
    with pytest.raises(DataContractError):
        ds.validate_dataset(df.drop("y_cs"))
    inf = df.with_columns(
        pl.when(pl.col("vol_20").is_not_null()).then(float("inf")).alias("vol_20")
    )
    with pytest.raises(DataContractError):
        ds.validate_dataset(inf)


def test_write_read_roundtrip_and_tamper_detection(tmp_path):
    px, iv = _inputs()
    df = _build(px, iv)
    out = a.write_dataset(df, tmp_path, {"horizon_days": 90})
    back, man = a.read_dataset(out)
    assert man["survivorship_bias"] is True and man["dataset_hash"] == a.content_hash(df)
    assert back.shape == df.shape
    (out / a.DATASET_FILE).write_bytes((out / a.DATASET_FILE).read_bytes() + b"x")
    with pytest.raises(a.DatasetError):
        a.read_dataset(out)


def test_mask_report_counts():
    px, iv = _inputs()
    df = _build(px, iv)
    by_year, by_q, md = a.mask_report(df, {"h": 90})
    assert by_year["rows"].sum() == df.height and by_year["usable"].sum() == df["usable"].sum()
    assert "sesgo de supervivencia" in md
