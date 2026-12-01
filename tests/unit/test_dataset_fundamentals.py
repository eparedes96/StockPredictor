"""Pruebas del rango transversal y la imputación de fundamentales (FS-5, ADR 0058)."""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.dataset import fundamentals as dfu
from stockpredictor.features import fundamentals as ff
from stockpredictor.quality import dataset_schemas as ds
from stockpredictor.quality.schemas import DataContractError
from stockpredictor.training import ridge as rg

D = dt.date


def feats_frame(dates, n, fin=(), null=()):
    """Features sintéticas: ``n`` empresas por fecha; el valor de la empresa i es i (+ fecha)."""
    rows = []
    for di, d in enumerate(dates):
        for i in range(n):
            cid = f"c{i}"
            is_fin = cid in fin
            r = {"company_id": cid, "date": d, "is_financial": is_fin}
            for f in ff.FEATURE_NAMES:
                na = is_fin and f not in ff.FINANCIAL_FEATURES
                gone = (cid, d, f) in null
                r[f] = None if (na or gone) else float((i * 7 + di) % n) + 0.5 * di
                r[f"{f}_status"] = "not_applicable" if na else "not_reported" if gone else "ok"
            rows.append(r)
    return pl.DataFrame(rows, schema_overrides={f: pl.Float64 for f in ff.FEATURE_NAMES})


def base_dataset(feats):
    return feats.select("company_id", "date").with_columns(
        usable=pl.lit(True), y_cs=pl.col("date").dt.ordinal_day().cast(pl.Float64)
    )


DATES = [D(2020, 1, 3), D(2020, 1, 10)]


def test_rank_range_and_columns():
    f = feats_frame(DATES, 12)
    out = dfu.attach_fundamentals(base_dataset(f), f, min_names=10)
    assert set(dfu.FUND_COLUMNS) <= set(out.columns)
    for c in dfu.FUND_RANK_COLUMNS:
        s = out[c].drop_nulls()
        assert s.min() == pytest.approx(-0.5) and s.max() == pytest.approx(0.5)
    assert out.height == f.height


def test_does_not_touch_masks_or_target():
    f = feats_frame(DATES, 12, null={("c1", DATES[0], "roe_ttm")})
    ds = base_dataset(f)
    out = dfu.attach_fundamentals(ds, f, min_names=10)
    assert out.select(ds.columns).sort("company_id", "date").equals(ds.sort("company_id", "date"))


def test_financial_not_applicable_is_null_with_status_and_does_not_rank():
    f = feats_frame(DATES, 12, fin={"c0", "c1"})
    out = dfu.attach_fundamentals(base_dataset(f), f, min_names=5)
    fin = out.filter(pl.col("company_id").is_in(["c0", "c1"]))
    assert fin["roa_ttm_rank"].null_count() == fin.height
    assert set(fin["roa_ttm_status"]) == {"not_applicable"}
    assert fin["roe_ttm_rank"].null_count() == 0  # sí aplica a financieras
    # las financieras no cuentan en el rango de roa: rango sobre las 10 no financieras
    nonfin = out.filter(~pl.col("company_id").is_in(["c0", "c1"]) & (pl.col("date") == DATES[0]))
    assert nonfin["roa_ttm_rank"].min() == pytest.approx(-0.5)
    assert nonfin["roa_ttm_rank"].max() == pytest.approx(0.5)


def test_min_names_nulls_thin_dates():
    f = feats_frame(DATES, 6)
    out = dfu.attach_fundamentals(base_dataset(f), f, min_names=10)
    assert all(out[c].null_count() == out.height for c in dfu.FUND_RANK_COLUMNS)
    assert out["roe_ttm"].null_count() == 0  # el valor crudo no se pierde


def test_missing_keys_and_duplicates_rejected():
    f = feats_frame(DATES, 12)
    with pytest.raises(dfu.FundamentalsAttachError):
        dfu.attach_fundamentals(base_dataset(f), f.head(f.height - 1), 10)
    with pytest.raises(dfu.FundamentalsAttachError):
        dfu.attach_fundamentals(base_dataset(f), pl.concat([f, f.head(1)]), 10)


def test_contract_rejects_inf_and_value_with_bad_status():
    f = feats_frame(DATES, 12)
    out = dfu.attach_fundamentals(base_dataset(f), f, min_names=10)
    bad = out.with_columns(
        pl.when(pl.int_range(pl.len()) == 0)
        .then(float("inf"))
        .otherwise(pl.col("roe_ttm"))
        .alias("roe_ttm")
    )
    with pytest.raises(DataContractError):
        ds.validate_fundamentals(bad)
    bad2 = out.with_columns(
        pl.when(pl.int_range(pl.len()) == 0)
        .then(pl.lit("stale"))
        .otherwise(pl.col("roe_ttm_status"))
        .alias("roe_ttm_status")
    )
    with pytest.raises(DataContractError):
        ds.validate_fundamentals(bad2)


def test_candidate_columns_follow_prereg():
    from stockpredictor.evaluation import preregistration as pre

    block = pre.load_phase2()
    assert dfu.candidate_columns(block, "ridge_fund") == dfu.FUND_RANK_COLUMNS
    both = dfu.candidate_columns(block, "ridge_price_fund")
    assert len(both) == 16 and both[8:] == dfu.FUND_RANK_COLUMNS
    with pytest.raises(KeyError):
        dfu.candidate_columns(block, "ridge_inventado")


def test_median_imputation_fills_nulls_with_train_median_only():
    f = feats_frame(DATES, 12, null={("c3", DATES[1], "roa_ttm")})
    out = dfu.attach_fundamentals(base_dataset(f), f, min_names=10)
    train = out.filter(pl.col("date") == DATES[0])
    test = out.filter(pl.col("date") == DATES[1])
    imp = rg.MedianImputer().fit(train, dfu.FUND_RANK_COLUMNS)
    filled = imp.transform(test)
    expect = train["roa_ttm_rank"].median()
    row = filled.filter(pl.col("company_id") == "c3")
    assert row["roa_ttm_rank"][0] == pytest.approx(expect)
    assert filled.select(dfu.FUND_RANK_COLUMNS).null_count().sum_horizontal()[0] == 0
    share = dfu.imputation_share(train, test, ["roa_ttm_rank"])
    assert share["test_null_share"][0] == pytest.approx(1 / 12)
    assert share["train_null_share"][0] == 0.0
