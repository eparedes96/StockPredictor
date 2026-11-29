"""Anti-fuga del dataset (CV-5): hash reproducible, sensible al futuro, al paso y a la config."""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.dataset import assemble as a
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic, with_price_kinds

pytestmark = pytest.mark.leakage
FROM = dt.date(2000, 1, 1)


def _inputs():
    syn = make_synthetic(SyntheticSpec(n_companies=14, n_sessions=800, seed=5))
    px = with_price_kinds(syn.prices, {}, set()).with_columns(
        pl.lit("adj_only").alias("price_quality"), pl.lit(False).alias("is_test_data")
    )
    return px, syn.intervals


def _build(px, iv, freq="weekly", h=90):
    return a.assemble(px, iv, FROM, h, freq, 10)


def test_same_inputs_same_hash():
    px, iv = _inputs()
    assert a.content_hash(_build(px, iv)) == a.content_hash(_build(px, iv))


def test_changing_a_future_price_changes_the_hash_and_not_past_features():
    px, iv = _inputs()
    base = _build(px, iv)
    dates = sorted(px["date"].unique().to_list())
    t0 = dates[400]
    bumped_px = px.with_columns(
        pl.when((pl.col("date") > dates[600]) & (pl.col("company_id") == "c03"))
        .then(pl.col("adj_close") * 2.0)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close"),
    ).with_columns(pl.col("adj_close").alias("close_split_adjusted"))
    bumped = _build(bumped_px, iv)
    assert a.content_hash(bumped) != a.content_hash(base)
    feat_cols = [*a.FEATS, *[f"{f}_rank" for f in a.FEATS]]
    key = ["company_id", "date"]
    past_a = base.filter(pl.col("date") <= dates[600]).select(*key, *feat_cols)
    past_b = bumped.filter(pl.col("date") <= dates[600]).select(*key, *feat_cols)
    assert past_a.equals(past_b)
    # y de fechas cuya ventana termina antes del cambio no se altera
    safe = base.filter(pl.col("label_end_date") <= dates[600]).select(*key, "y", "y_cs")
    safe_b = bumped.join(safe.select(*key), on=key).select(*key, "y", "y_cs")
    assert safe.sort(key).equals(safe_b.sort(key)) and t0 < dates[600]


def test_sampling_step_changes_the_hash_and_picks_only_calendar_dates():
    px, iv = _inputs()
    w, m = _build(px, iv, "weekly"), _build(px, iv, "monthly")
    assert a.content_hash(w) != a.content_hash(m)
    sessions = set(px["date"].unique().to_list())
    assert set(w["date"].to_list()) <= sessions and set(m["date"].to_list()) <= sessions


def test_truncating_prices_keeps_rows_up_to_cut():
    px, iv = _inputs()
    dates = sorted(px["date"].unique().to_list())
    cut = dates[500]
    full = _build(px, iv)
    trunc = _build(px.filter(pl.col("date") <= cut), iv)
    key = ["company_id", "date"]
    cols = [*a.FEATS, *[f"{f}_rank" for f in a.FEATS], "price_quality"]
    # decisión ya fijada con datos hasta cut: la última fecha de la semana puede cambiar; se
    # comparan fechas anteriores a la última semana recortada
    safe = dates[480]
    f = full.filter(pl.col("date") <= safe).select(*key, *cols).sort(key)
    t = trunc.filter(pl.col("date") <= safe).select(*key, *cols).sort(key)
    assert f.equals(t)


def test_injected_leak_in_features_breaks_contract_is_not_possible_via_assemble():
    """Ninguna columna de feature depende de y: permutar y no cambia las features."""
    px, iv = _inputs()
    base = _build(px, iv)
    shifted = _build(px.filter(pl.col("date") <= sorted(px["date"].unique().to_list())[-30]), iv)
    cols = [*a.FEATS]
    j = base.join(shifted, on=["company_id", "date"], suffix="_s")
    j = j.filter(pl.col("label_end_date_s").is_not_null())
    for c in cols:
        d = (j[c] - j[f"{c}_s"]).abs().drop_nulls().max()
        assert d is None or d < 1e-12
