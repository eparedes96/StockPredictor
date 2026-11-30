"""Anti-fuga de CV-6: purga, embargo, reserva global y ajuste solo con train."""

import dataclasses
import datetime as dt

import polars as pl
import pytest

from stockpredictor.evaluation import windows
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.training import folds as fo
from stockpredictor.transform.normalize import RobustZ
from stockpredictor.transform.panel import build_skeleton, sessions_table

pytestmark = pytest.mark.leakage
PARAMS = fo.FoldParams(
    min_train_years=3, min_test_years=1, step_months=12, embargo_sessions=5, final_test_years=2
)


def _plan(h, freq, params=PARAMS, n_sessions=3500):
    syn = make_synthetic(SyntheticSpec(n_companies=6, n_sessions=n_sessions, seed=3))
    s = sessions_table(syn.prices)
    dec = fo.decision_table(build_skeleton(s, syn.intervals, h, freq))
    return fo.walk_forward_splits(dec, s, params), s, dec


@pytest.fixture(scope="module", params=[(90, "weekly"), (365, "monthly")])
def planned(request):
    return _plan(*request.param)


def test_label_end_of_train_before_test_minus_embargo(planned):
    plan, s, _ = planned
    assert len(plan.folds) >= 3
    for f in plan.folds:
        assert f.train["label_end_date"].max() < f.test["date"].min()
        assert f.train["exit_si"].max() + PARAMS.embargo_sessions < f.test["si"].min()


def test_train_and_test_disjoint_and_ordered(planned):
    plan, _, _ = planned
    for f in plan.folds:
        assert not f.train["date"].is_in(f.test["date"].implode()).any()
        assert f.train["date"].max() < f.test["date"].min()
    los = [f.test_lo for f in plan.folds]
    assert los == sorted(los)
    for a, b in zip(plan.folds, plan.folds[1:], strict=False):  # tests no se solapan
        assert a.test["date"].max() < b.test["date"].min()


def test_no_reserved_date_anywhere(planned):
    plan, _, _ = planned
    assert plan.reserved.height > 0
    for f in plan.folds:
        for part in (f.train, f.test):
            assert part["date"].max() < plan.reserve_start
            assert part["exit_si"].max() < plan.exit_limit_si
            assert part["exit_si"].max() + PARAMS.embargo_sessions < plan.reserve_si
        for sp in fo.inner_splits(f.train, 3, PARAMS.embargo_sessions, plan):
            assert sp.val["date"].max() < plan.reserve_start


def test_injected_reserved_date_fires(planned):
    plan, _, _ = planned
    f = plan.folds[0]
    bad = pl.concat([f.train, plan.reserved.head(1)])
    with pytest.raises(fo.FoldLeakageError):
        fo.check_fold(dataclasses.replace(f, train=bad), plan)
    with pytest.raises(fo.FoldLeakageError):
        fo.check_fold(dataclasses.replace(f, test=pl.concat([f.test, plan.reserved.head(1)])), plan)
    with pytest.raises(fo.FoldLeakageError):
        fo.inner_splits(bad, 3, PARAMS.embargo_sessions, plan)


def test_injected_overlap_and_missing_purge_fire(planned):
    plan, _, dec = planned
    f = plan.folds[1]
    with pytest.raises(fo.FoldLeakageError):  # una fecha del test en el train
        fo.check_fold(dataclasses.replace(f, train=pl.concat([f.train, f.test.head(1)])), plan)
    # una fecha justo antes del test: su etiqueta cae dentro del embargo/test
    near = (
        dec.filter((pl.col("date") < f.test["date"].min()) & pl.col("exit_si").is_not_null())
        .select(fo.DECISION_COLUMNS)
        .tail(1)
    )
    with pytest.raises(fo.FoldLeakageError):
        fo.check_fold(dataclasses.replace(f, train=pl.concat([f.train, near]).unique()), plan)


def test_inner_splits_purged_and_inside_train(planned):
    plan, _, _ = planned
    f = plan.folds[-1]
    sp = fo.inner_splits(f.train, 3, PARAMS.embargo_sessions, plan)
    assert len(sp) >= 2
    for s in sp:
        assert s.train["exit_si"].max() + PARAMS.embargo_sessions < s.val["si"].min()
        assert s.val["date"].max() <= f.train["date"].max()
        assert not s.val["date"].is_in(f.test["date"].implode()).any()


def test_changing_future_data_does_not_change_past_folds():
    """Prolongar la serie cambia la reserva, pero los folds con test antes de ella no cambian
    sus fechas de train ni de test para una misma ``dev_end``: aquí se recorta la serie."""
    plan, s, dec = _plan(90, "weekly", n_sessions=3500)
    shorter, _, _ = _plan(90, "weekly", n_sessions=3200)
    assert len(shorter.folds) <= len(plan.folds)
    # con n_sessions distinto la reserva cambia: el primer fold, que depende solo del train mínimo,
    # conserva su inicio de test y su train.
    a, b = plan.folds[0], shorter.folds[0]
    assert a.test_lo == b.test_lo
    assert a.train.equals(b.train)


def test_first_fold_matches_p1_0_bounds(planned):
    plan, s, dec = planned
    mature = dec.filter(pl.col("exit_si").is_not_null())
    b = windows.oos_bounds(
        s, mature.select("date", "si", "exit_si"), prices_from=s["date"].min(),
        train_years=PARAMS.min_train_years, embargo_sessions=PARAMS.embargo_sessions,
        final_test_years=PARAMS.final_test_years,
    )  # fmt: skip
    assert plan.folds[0].test_start_si == b.test_start_si
    assert plan.exit_limit_si == b.exit_limit_si
    assert plan.folds[0].train["date"].max() <= s["date"].min().replace(
        year=s["date"].min().year + 3
    )


def test_fit_uses_only_train_rows_and_ignores_test_perturbation():
    plan, s, dec = _plan(90, "weekly")
    syn = make_synthetic(SyntheticSpec(n_companies=6, n_sessions=3500, seed=3))
    x = syn.prices.select("company_id", "date", pl.col("adj_close").log().alias("f")).filter(
        pl.col("date").is_in(dec["date"].implode())
    )
    f = plan.folds[2]
    base = fo.fit_fold(f, x, RobustZ, ["f"])
    test_dates = f.test["date"]
    perturbed = x.with_columns(
        pl.when(pl.col("date").is_in(test_dates.implode()))
        .then(pl.col("f") * 50 + 7)
        .otherwise(pl.col("f"))
        .alias("f")
    )
    after = fo.fit_fold(f, perturbed, RobustZ, ["f"])
    assert base.transformer.state == after.transformer.state
    assert base.train.equals(after.train)
    # y perturbar el train sí cambia el estado (el detector no es ciego)
    train_dates = f.train["date"]
    pert_train = x.with_columns(
        pl.when(pl.col("date").is_in(train_dates.implode()))
        .then(pl.col("f") * 50 + 7)
        .otherwise(pl.col("f"))
        .alias("f")
    )
    assert fo.fit_fold(f, pert_train, RobustZ, ["f"]).transformer.state != base.transformer.state


def test_immature_dates_never_in_folds():
    plan, _, dec = _plan(365, "monthly")
    immature = dec.filter(pl.col("exit_si").is_null())["date"]
    assert immature.len() > 0
    for f in plan.folds:
        for part in (f.train, f.test):
            assert not part["date"].is_in(immature.implode()).any()


def test_params_validation_and_insufficient_data():
    with pytest.raises(ValueError):
        fo.FoldParams(3, 2, 12, 5, 2)  # paso menor que el bloque de test
    p = dataclasses.replace(PARAMS, min_train_years=30)
    with pytest.raises(fo.InsufficientDataError):
        _plan(90, "weekly", p)
    assert fo.add_months(dt.date(2020, 1, 31), 1) == dt.date(2020, 2, 29)
