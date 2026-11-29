"""Anti-fuga de CV-8: el estado ajustado no cambia al perturbar datos de test ni futuros."""

from __future__ import annotations

import polars as pl
import pytest

from cv8_helpers import make_inputs, small_config
from stockpredictor.training import folds as fo
from stockpredictor.training import ridge as rg
from stockpredictor.training import run as tr

pytestmark = pytest.mark.leakage


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    import yaml

    p = tmp_path_factory.mktemp("leak")
    ds, inter = make_inputs(p, signal=0.0003)
    cfg = small_config(p)
    inp = tr.load_inputs(ds, inter)
    pre = yaml.safe_load((cfg / "preregistered.yaml").read_text(encoding="utf8"))
    plan = fo.walk_forward_splits(inp.decisions, inp.sessions, fo.FoldParams.from_config(pre))
    rows = inp.df.filter(tr.row_mask(None))
    return inp, plan, rows


def _run(rows, plan):
    return tr.walk_forward_predict(rows, plan, tr.RANK_COLS, [0.1, 1.0, 10.0], False, 10)


def test_perturbing_future_rows_leaves_earlier_fitted_state_unchanged(setup):
    _, plan, rows = setup
    k = 3
    cut = plan.folds[k].test["date"].min()
    _, base = _run(rows, plan)
    noisy = rows.with_columns(
        pl.when(pl.col("date") >= cut)
        .then(pl.col("y_cs") * -7.0 + 1.0)
        .otherwise(pl.col("y_cs"))
        .alias("y_cs"),
        pl.when(pl.col("date") >= cut)
        .then(0.5)
        .otherwise(pl.col("ret_21d_rank"))
        .alias("ret_21d_rank"),
    )
    _, pert = _run(noisy, plan)
    for j in range(k + 1):  # el train del fold j termina antes del test del fold j <= k
        assert base[j]["alpha"] == pert[j]["alpha"]
        assert base[j]["coef"] == pert[j]["coef"]
        assert base[j]["intercept"] == pert[j]["intercept"]
    assert base[-1]["coef"] != pert[-1]["coef"]  # el control: los folds posteriores sí cambian


def test_perturbing_test_block_does_not_change_that_folds_state(setup):
    _, plan, rows = setup
    f = plan.folds[2]
    _, base = _run(rows, plan)
    noisy = rows.with_columns(
        pl.when(pl.col("date").is_in(f.test["date"].implode()))
        .then(pl.col("y_cs") + 5.0)
        .otherwise(pl.col("y_cs"))
        .alias("y_cs")
    )
    _, pert = _run(noisy, plan)
    assert base[2]["coef"] == pert[2]["coef"] and base[2]["alpha"] == pert[2]["alpha"]


def test_select_alpha_ignores_rows_outside_train_dates(setup):
    _, plan, rows = setup
    f = plan.folds[1]
    tr_rows = f.rows(rows, "train")
    args = (f.train, list(tr.RANK_COLS), [0.1, 1.0, 10.0, 100.0], 3, 5, 10)
    a0, s0 = rg.select_alpha(tr_rows, *args)
    junk = f.rows(rows, "test").with_columns(y_cs=pl.col("y_cs") * 100)
    a1, s1 = rg.select_alpha(pl.concat([tr_rows, junk]), *args)
    assert (a0, s0) == (a1, s1)


def test_market_component_uses_only_matured_labels(setup):
    inp, _, _ = setup
    df = inp.df
    base = tr.market_component(df)
    t = sorted(df["date"].unique().to_list())[300]
    noisy = df.with_columns(
        pl.when(pl.col("label_end_date") > t).then(9.0).otherwise(pl.col("y_med")).alias("y_med")
    )
    pert = tr.market_component(noisy)
    a = base.filter(pl.col("date") <= t).sort("date")["market"].fill_nan(None).to_list()
    b = pert.filter(pl.col("date") <= t).sort("date")["market"].fill_nan(None).to_list()
    assert a == b
