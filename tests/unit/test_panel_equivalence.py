"""Equivalencia numérica del panel movido a ``transform/`` con la implementación previa a CV-2."""

import datetime as dt

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from legacy_panel_reference import build_panel as legacy_build_panel
from legacy_panel_reference import signal_table as legacy_signal_table
from stockpredictor.evaluation import p1_0
from stockpredictor.evaluation import panel as pn
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.transform.panel import sessions_table

D = dt.date


def _messy(seed=2, n_sessions=1200):
    syn = make_synthetic(SyntheticSpec(n_companies=15, n_sessions=n_sessions, seed=seed))
    px = syn.prices
    dates = sorted(px["date"].unique().to_list())
    # huecos de precio, una empresa que sale y otra que entra tarde
    px = px.filter(
        ~((pl.col("company_id") == "c03") & pl.col("date").is_between(dates[300], dates[330]))
        & ~((pl.col("company_id") == "c07") & (pl.col("date") > dates[800]))
        & ~((pl.col("company_id") == "c09") & (pl.col("date") < dates[200]))
    )
    iv = pl.DataFrame(
        {
            "company_id": [f"c{i:02d}" for i in range(15)] + ["c00"],
            "valid_from": [dates[0]] * 5 + [dates[100]] * 10 + [dates[900]],
            "valid_to": [None] * 8 + [dates[1000]] * 2 + [None] * 5 + [None],
        },
        schema={"company_id": pl.String, "valid_from": pl.Date, "valid_to": pl.Date},
    )
    return px, iv


@pytest.mark.parametrize("horizon,freq", [(90, "weekly"), (365, "monthly"), (1500, "monthly")])
def test_new_panel_matches_legacy_panel(horizon, freq):
    px, iv = _messy()
    clean = pn.clean_prices(px)
    sessions = sessions_table(clean)
    new_sig = pn.signal_table(clean, sessions)
    old_sig = legacy_signal_table(clean, sessions)
    assert_frame_equal(new_sig, old_sig)
    elig = clean.filter(pl.col("date").dt.day() != 15).select("company_id", "date")
    for eligible in (None, elig):
        new = pn.build_panel(new_sig, sessions, iv, horizon, freq, eligible)
        old = legacy_build_panel(old_sig, sessions, iv, horizon, freq, eligible)
        assert new.height == old.height
        assert_frame_equal(new, old, check_exact=False, abs_tol=1e-9, rel_tol=1e-9)


def test_p1_0_summary_is_unchanged_on_synthetic_prices(monkeypatch):
    """``p1_0.run`` da las mismas cifras con el panel nuevo que con el anterior (1e-9)."""
    px, iv = _messy(3, n_sessions=4500)
    params = p1_0.Params(
        horizons=(90,),
        descriptive_horizons=(),
        train_years_grid=(5,),
        primary_train_years=5,
        n_perm=50,
        min_names=5,
    )
    new = p1_0.run(px, iv, D(2000, 1, 3), params)
    monkeypatch.setattr(pn, "build_panel", legacy_build_panel)
    old = p1_0.run(px, iv, D(2000, 1, 3), params)
    assert new.signals.height > 0 and new.n_eff.height > 0
    for name in ("summary", "n_eff", "signals", "permutation", "coverage", "target_corr"):
        assert_frame_equal(
            getattr(new, name), getattr(old, name), check_exact=False, abs_tol=1e-9, rel_tol=1e-9
        )
