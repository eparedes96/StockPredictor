"""Anti-fuga de la normalización e imputación de fundamentales (FS-5, ADR 0058)."""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.dataset import fundamentals as dfu
from stockpredictor.features import fundamentals as ff
from stockpredictor.training import folds as fo
from stockpredictor.training import ridge as rg

pytestmark = pytest.mark.leakage
D = dt.date
DATES = [D(2020, 1, 3) + dt.timedelta(days=7 * k) for k in range(6)]


def frame(shift=None):
    rows = []
    for di, d in enumerate(DATES):
        for i in range(12):
            r = {"company_id": f"c{i}", "date": d, "is_financial": False}
            for j, f in enumerate(ff.FEATURE_NAMES):
                v = float((i * (j + 3) + di) % 13) + 0.1 * i
                if shift and d == shift[0] and f == shift[1] and i == 0:
                    v += shift[2]
                r[f] = v
                r[f"{f}_status"] = "ok"
            rows.append(r)
    return pl.DataFrame(rows)


def attach(f):
    ds = f.select("company_id", "date")
    return dfu.attach_fundamentals(ds, f, min_names=10).sort("company_id", "date")


def test_future_date_change_does_not_alter_past_ranks():
    a = attach(frame())
    b = attach(frame(shift=(DATES[-1], "roe_ttm", 1e6)))
    past = [c for c in a.columns]
    assert (
        a.filter(pl.col("date") < DATES[-1])
        .select(past)
        .equals(b.filter(pl.col("date") < DATES[-1]).select(past))
    )
    assert not a.equals(b)  # el cambio sí afecta a su propia fecha


def test_same_date_other_features_do_not_leak_between_columns():
    a = attach(frame())
    b = attach(frame(shift=(DATES[2], "roa_ttm", 1e6)))
    cols = [c for c in dfu.FUND_RANK_COLUMNS if c != "roa_ttm_rank"]
    assert a.select(cols).equals(b.select(cols))


def test_imputer_state_ignores_test_rows():
    out = attach(frame())
    train = out.filter(pl.col("date") < DATES[3])
    test_a = out.filter(pl.col("date") >= DATES[3])
    test_b = test_a.with_columns(
        [pl.lit(0.5).alias(c) for c in dfu.FUND_RANK_COLUMNS]  # perturbación enorme del test
    )
    m1 = rg.MedianImputer().fit(train, dfu.FUND_RANK_COLUMNS).medians
    m2 = rg.MedianImputer().fit(train, dfu.FUND_RANK_COLUMNS).medians
    assert m1 == m2
    # transformar test distinto no cambia el estado ajustado
    imp = rg.MedianImputer().fit(train, dfu.FUND_RANK_COLUMNS)
    before = dict(imp.medians)
    imp.transform(test_a)
    imp.transform(test_b)
    assert imp.medians == before


def test_fit_fold_uses_only_train_rows():
    out = attach(frame()).with_columns(
        pl.when(pl.col("date") >= DATES[4])
        .then(None)
        .otherwise(pl.col("roe_ttm_rank"))
        .alias("roe_ttm_rank")
    )
    train_dates, test_dates = DATES[:4], DATES[4:]
    fold = fo.Fold(
        index=0,
        train=pl.DataFrame({"date": train_dates}),
        test=pl.DataFrame({"date": test_dates}),
        test_lo=test_dates[0],
        test_hi=test_dates[-1] + dt.timedelta(days=1),
        test_start_si=4,
    )
    fd = fo.fit_fold(fold, out, rg.MedianImputer, dfu.FUND_RANK_COLUMNS)
    assert fd.test["roe_ttm_rank"].null_count() == 0
    expect = out.filter(pl.col("date").is_in(train_dates))["roe_ttm_rank"].median()
    assert fd.test["roe_ttm_rank"][0] == pytest.approx(expect)


def test_module_has_no_date_joins():
    import inspect

    src = inspect.getsource(dfu)
    assert "join_asof" not in src and "merge_asof" not in src
