"""Tests anti-fuga del target y del panel (CV-2).

Cada test altera datos que NO deben afectar a la fila ``t`` y exige que la fila no cambie; el
último comprueba que una fuga inyectada sí dispara el detector.
"""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.testing.synthetic import SyntheticSpec, leaky_feature, make_synthetic
from stockpredictor.transform import target as tg
from stockpredictor.transform.panel import build_skeleton, sessions_table

pytestmark = pytest.mark.leakage
NO_EXITS = pl.DataFrame(schema={"company_id": pl.String, "exit_reason": pl.String})
H = 90


def _panel(prices, intervals, freq=None):
    s = sessions_table(prices)
    sk = build_skeleton(s, intervals, H, freq)
    return tg.compute_target(sk, tg.price_table(prices), None, NO_EXITS)


@pytest.fixture(scope="module")
def syn():
    return make_synthetic(SyntheticSpec(n_companies=10, n_sessions=700, seed=21))


def _rows(panel, date):
    return panel.filter(pl.col("date") == date).sort("company_id")


def test_target_ignores_prices_after_label_end_date(syn):
    base = _panel(syn.prices, syn.intervals)
    t = sorted(base["date"].unique().to_list())[100]
    row = _rows(base, t)
    end = row["label_end_date"][0]
    changed = syn.prices.with_columns(
        pl.when(pl.col("date") > end)
        .then(pl.col("adj_close") * 7.3)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close")
    )
    after = _rows(_panel(changed, syn.intervals), t)
    assert row["y"].to_list() == after["y"].to_list()
    assert row["y_cs"].to_list() == after["y_cs"].to_list()
    assert row["label_end_date"].to_list() == after["label_end_date"].to_list()


def test_target_ignores_prices_before_entry(syn):
    base = _panel(syn.prices, syn.intervals)
    t = sorted(base["date"].unique().to_list())[200]
    row = _rows(base, t)
    entry = row["entry_date"][0]
    changed = syn.prices.with_columns(
        pl.when(pl.col("date") < entry)
        .then(pl.col("adj_close") * 0.37)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close")
    )
    after = _rows(_panel(changed, syn.intervals), t)
    # el precio en t sí existe (solo se comprueba que haya precio): el valor no entra en y
    assert row["y"].to_list() == pytest.approx(after["y"].to_list(), abs=1e-12)
    assert row["y_cs"].to_list() == pytest.approx(after["y_cs"].to_list(), abs=1e-12)


def test_y_cs_uses_only_same_date(syn):
    base = _panel(syn.prices, syn.intervals)
    dates = sorted(base["date"].unique().to_list())
    t = dates[150]
    other = dates[300]
    changed = base.drop("y_med", "y_cs").with_columns(
        pl.when(pl.col("date") == other).then(pl.col("y") + 5.0).otherwise(pl.col("y")).alias("y")
    )
    # recalcular la mediana desde y (misma lógica que compute_target) en las filas alteradas
    med = changed.group_by("date").agg(pl.col("y").median().alias("m"))
    chk = changed.join(med, on="date").with_columns((pl.col("y") - pl.col("m")).alias("cs"))
    assert chk.filter(pl.col("date") == t).sort("company_id")["cs"].to_list() == pytest.approx(
        _rows(base, t)["y_cs"].to_list(), abs=1e-12
    )


def test_last_n_sessions_are_not_label_available(syn):
    panel = _panel(syn.prices, syn.intervals)
    s = sessions_table(syn.prices)
    last = s["date"][-1]
    cutoff = last - dt.timedelta(days=H)
    not_ready = panel.filter(pl.col("date") >= cutoff)
    # toda fecha cuya entrada + N supera la última sesión carece de etiqueta
    assert (
        not not_ready.filter(pl.col("label_available") & pl.col("entry_date").is_not_null())
        .filter(pl.col("entry_date") + dt.timedelta(days=H) > last)
        .height
    )
    tail = panel.filter(pl.col("date") == last)
    assert not tail["label_available"].any() and tail["y"].null_count() == tail.height
    assert (
        panel.filter(~pl.col("label_available"))["y"].null_count()
        == panel.filter(~pl.col("label_available")).height
    )
    # y no madura nunca por ventana incompleta: label_end_date <= última sesión conocida
    assert panel["label_end_date"].drop_nulls().max() <= last


def test_entry_uses_exchange_calendar_not_company_calendar(syn):
    """La entrada es la sesión siguiente del calendario de la cotización, no la siguiente fecha
    con precio de la empresa: si la empresa no cotiza ese día, el target es nulo (sin relleno)."""
    s = sessions_table(syn.prices)
    t = s["date"][100]
    entry = s["date"][101]
    px = syn.prices.filter(~((pl.col("company_id") == "c03") & (pl.col("date") == entry)))
    panel = _panel(px, syn.intervals)
    r = panel.filter((pl.col("company_id") == "c03") & (pl.col("date") == t)).row(0, named=True)
    assert r["entry_date"] == entry
    assert r["y"] is None and r["exit_reason"] == "price_gap"


def test_future_data_does_not_change_past_rows(syn):
    """Truncar el histórico en T no cambia ninguna fila ``y``/``y_cs`` madura."""
    full = _panel(syn.prices, syn.intervals)
    s = sessions_table(syn.prices)
    cut = s["date"][450]
    part = _panel(syn.prices.filter(pl.col("date") <= cut), syn.intervals)
    mature = part.filter(pl.col("label_available"))
    joined = mature.join(full, on=["date", "company_id"], suffix="_full")
    assert joined.height == mature.height > 0
    for col in ("y", "y_med", "y_cs", "label_end_date"):
        a = joined[col].to_list()
        b = joined[f"{col}_full"].to_list()
        assert a == pytest.approx(b, abs=1e-12) if col != "label_end_date" else a == b


def test_injected_leak_is_detected(syn):
    """Una característica construida con el target futuro (la fuga inyectada) da un RankIC casi
    perfecto; una característica sin fuga, no: el detector de los tests dispara solo con la fuga."""
    import numpy as np

    from stockpredictor.evaluation import metrics

    panel = _panel(syn.prices, syn.intervals, "weekly").filter(pl.col("y_cs").is_not_null())
    leaky = leaky_feature(panel, noise_sd=0.01)
    ic_leak = metrics.rank_ic_by_date(leaky, "leak", 5)["ic"].drop_nulls()
    rng = np.random.default_rng(0)
    clean = panel.with_columns(pl.Series("noise", rng.normal(size=panel.height)))
    ic_clean = metrics.rank_ic_by_date(clean, "noise", 5)["ic"].drop_nulls()
    assert ic_leak.mean() > 0.9
    assert abs(ic_clean.mean()) < 0.1
