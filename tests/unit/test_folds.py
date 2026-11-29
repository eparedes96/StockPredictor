import datetime as dt

import polars as pl
import pytest

from stockpredictor.evaluation.preregistration import load_signed
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.training import folds as fo
from stockpredictor.training import test_access as ta
from stockpredictor.transform.panel import build_skeleton, sessions_table


def _plan():
    syn = make_synthetic(SyntheticSpec(n_companies=5, n_sessions=2600, seed=5))
    s = sessions_table(syn.prices)
    dec = fo.decision_table(build_skeleton(s, syn.intervals, 90, "weekly"))
    return fo.walk_forward_splits(dec, s, fo.FoldParams(3, 1, 12, 5, 2)), s


def test_params_from_signed_config():
    import yaml

    from stockpredictor.evaluation.preregistration import CONFIG_DIR

    val = yaml.safe_load((CONFIG_DIR / "validation.yaml").read_text(encoding="utf8"))
    p = fo.FoldParams.from_config(load_signed(), val)
    assert (p.min_train_years, p.min_test_years, p.step_months) == (8, 1, 12)
    assert (p.embargo_sessions, p.final_test_years, p.inner_n_splits) == (5, 3, 3)


def test_last_fold_absorbs_remainder_and_covers_dev():
    plan, _ = _plan()
    last = plan.folds[-1]
    assert last.test["date"].max() == plan.dev_end
    assert (last.test["date"].max() - last.test["date"].min()).days >= 360
    for f in plan.folds[:-1]:
        assert (f.test["date"].max() - f.test["date"].min()).days < 366


def test_plan_table_and_neff_and_subsamples():
    plan, _ = _plan()
    t = fo.plan_table(plan, 90)
    assert t.height == len(plan.folds)
    assert (t["n_eff"] >= 1).all() and (t["n_eff_min"] <= t["n_eff_max"]).all()
    f = plan.folds[0]
    subs = fo.fold_subsamples(f, 90)
    assert len(subs) >= 1
    d = f.test.sort("entry_date")
    for idx in subs:
        e, x = d["entry_date"].to_list(), d["label_end_date"].to_list()
        for a, b in zip(idx, idx[1:], strict=False):
            assert x[a] <= e[b]  # etiquetas disjuntas


def test_diagram_has_one_row_per_fold():
    plan, s = _plan()
    out = fo.render_diagram(plan, s)
    assert out.count("\n") == len(plan.folds) + 1
    assert "E" in out and "T" in out and "R" in out


def test_test_access_closed_by_default_and_bonferroni(tmp_path):
    pre = load_signed()
    assert ta.final_test_allowed(pre) is False
    log = tmp_path / "log.csv"
    with pytest.raises(ta.FinalTestClosed):
        ta.register_test_access(
            candidate_hash="a", universe_id="ibex35", horizon_days=90,
            requested_by="x", reason="r", allowed=False, path=log,
        )  # fmt: skip
    assert not log.exists()
    kw = dict(universe_id="ibex35", horizon_days=90, requested_by="x", reason="r", allowed=True)
    assert (
        ta.register_test_access(candidate_hash="a", path=log, today=dt.date(2030, 1, 1), **kw) == 1
    )
    assert ta.register_test_access(candidate_hash="b", path=log, **kw) == 2
    with pytest.raises(ta.TestAlreadyQueried):
        ta.register_test_access(candidate_hash="a", path=log, **kw)
    assert ta.bonferroni(0.03, ta.n_hashes(log)) == pytest.approx(0.06)
    assert ta.bonferroni(0.6, 3) == 1.0
    assert pl.read_csv(log).height == 2
