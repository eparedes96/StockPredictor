"""predict-baselines: paridad con el panel de CV-3, frescura, estado, idempotencia y registro."""

import datetime as dt
import json

import numpy as np
import polars as pl
import pytest

from stockpredictor.features import baselines as bl
from stockpredictor.features import technical
from stockpredictor.inference import archive
from stockpredictor.inference import baselines as ib
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic
from stockpredictor.transform.panel import sessions_table

D = dt.date
SETTINGS = ib.Settings(
    horizons=(90,),
    sampling={90: "weekly"},
    max_stale_weekdays=3,
    min_members_with_prices=0.8,
    min_names=10,
)


@pytest.fixture(scope="module")
def syn():
    return make_synthetic(SyntheticSpec(n_companies=15, n_sessions=900, seed=3))


def interim(prices, h="int1", sha="a" * 64):
    return ib.Interim(prices=prices, events=None, interim_hash=h, prices_sha256=sha)


def t_index(prices, k):
    return sessions_table(prices)["date"][k]


def test_signals_reproduce_cv3_panel(syn):
    """Paridad con el panel de CV-3: la señal archivada = la columna de baseline_signals en t."""
    t = t_index(syn.prices, 600)
    res = ib.build_predictions(interim(syn.prices), syn.intervals, t, SETTINGS)
    px = syn.prices.filter(pl.col("date") <= t)  # el panel de CV-3 solo con datos hasta t
    s = sessions_table(px)
    panel = bl.baseline_signals(technical.feature_table(px, s)).filter(pl.col("date") == t)
    for signal, model_id in ib.SIGNAL_TO_MODEL.items():
        got = res.rows.filter(pl.col("model_id") == model_id).sort("company_id")
        exp = panel.select("company_id", signal).drop_nulls().sort("company_id")
        assert got["company_id"].to_list() == exp["company_id"].to_list()
        np.testing.assert_allclose(got["prediction"].to_numpy(), exp[signal].to_numpy(), atol=1e-12)
        rk = got["prediction_rank"].to_numpy()
        assert rk.min() == pytest.approx(-0.5) and rk.max() == pytest.approx(0.5)
        assert rk.mean() == pytest.approx(0.0, abs=1e-12)
    assert (res.rows["decision_date"] == t).all()
    assert res.rows["prediction"].is_finite().all()


def test_status_and_expected_label_end(syn):
    early = ib.build_predictions(
        interim(syn.prices), syn.intervals, t_index(syn.prices, 400), SETTINGS
    )
    assert set(early.rows["prediction_status"]) == {"matured"}
    assert early.rows["label_end_date_exact"].all()
    last = syn.prices["date"].max()
    live = ib.build_predictions(interim(syn.prices), syn.intervals, last, SETTINGS)
    assert set(live.rows["prediction_status"]) == {"pending"}
    assert not live.rows["label_end_date_exact"].any()
    entry = dt.date.fromisoformat(str(np.busday_offset(last, 1, roll="forward")))
    assert set(live.rows["label_end_date_expected"]) == {entry + dt.timedelta(days=90)}
    assert not live.rows["made_ex_post"].any()


def test_market_row_present_with_market_company_id(syn):
    t = t_index(syn.prices, 600)
    res = ib.build_predictions(interim(syn.prices), syn.intervals, t, SETTINGS)
    m = res.rows.filter(pl.col("prediction_kind") == "market_return")
    assert m.height == 1 and m["company_id"][0] == "__market__"
    assert m["prediction_rank"][0] is None


def test_stale_data_blocks(syn):
    last = syn.prices["date"].max()
    ok = last + dt.timedelta(days=3)
    ib.build_predictions(interim(syn.prices), syn.intervals, ok, SETTINGS)  # <= 3 laborables
    with pytest.raises(ib.BlockedError, match="obsoletos"):
        ib.build_predictions(
            interim(syn.prices), syn.intervals, last + dt.timedelta(days=14), SETTINGS
        )


def test_incomplete_last_session_blocks(syn):
    last = syn.prices["date"].max()
    ids = syn.prices["company_id"].unique().sort().to_list()
    partial = syn.prices.filter(~((pl.col("date") == last) & pl.col("company_id").is_in(ids[2:])))
    with pytest.raises(ib.BlockedError, match="incompleta"):
        ib.build_predictions(interim(partial), syn.intervals, last, SETTINGS)


def test_test_data_is_refused(syn):
    p = syn.prices.with_columns(is_test_data=pl.lit(True))
    with pytest.raises(ib.TestDataError):
        ib.build_predictions(interim(p), syn.intervals, syn.prices["date"].max(), SETTINGS)
    ok = ib.build_predictions(
        interim(p), syn.intervals, syn.prices["date"].max(), SETTINGS, allow_test_data=True
    )
    assert ok.rows["is_test_data"].all()


def _write_interim(path, prices, h="int1", sha="a" * 64):
    path.mkdir(parents=True)
    prices.write_parquet(path / ib.PRICES_FILE)
    (path / ib.MANIFEST_FILE).write_text(
        json.dumps(
            {
                "interim_hash": h,
                "built_at": "2026-11-29T10:00:00+00:00",
                "outputs": {ib.PRICES_FILE: {"sha256": sha, "rows": prices.height}},
            }
        ),
        encoding="utf8",
    )
    return path


def test_predict_and_archive_is_idempotent_and_registers(tmp_path, syn):
    inter = _write_interim(tmp_path / "interim" / "int1", syn.prices)
    t = t_index(syn.prices, 600)
    kw = dict(
        archive_root=tmp_path / "pred",
        models_dir=tmp_path / "models",
        runs_dir=tmp_path / "runs",
        settings=SETTINGS,
        commit="abc123",
    )
    r1 = ib.predict_and_archive(inter, syn.intervals, t, **kw)
    assert r1.appended.written == r1.prediction.rows.height > 0
    first = archive.read_archive(tmp_path / "pred")
    r2 = ib.predict_and_archive(inter, syn.intervals, t, **kw)  # mismo día, misma instantánea
    assert (r2.appended.written, r2.appended.skipped_identical) == (0, first.height)
    after = archive.read_archive(tmp_path / "pred")
    assert after.sort(archive.pq.KEY).equals(first.sort(archive.pq.KEY))
    metas = list((tmp_path / "models").rglob("metadata.json"))
    assert len(metas) == 4  # 3 señales + mercado, un horizonte
    run = json.loads((r1.run_dir / "run.json").read_text(encoding="utf8"))
    assert run["data_hash"] == "a" * 64 and run["commit"] == "abc123" and run["seeds"] is None
    assert set(first["code_commit"]) == {"abc123"}


def test_regenerating_from_same_snapshot_gives_same_rows(syn):
    t = t_index(syn.prices, 600)
    a = ib.build_predictions(interim(syn.prices), syn.intervals, t, SETTINGS)
    b = ib.build_predictions(interim(syn.prices), syn.intervals, t, SETTINGS)
    cols = [c for c in a.rows.columns if c != "archived_at"]
    assert a.rows.select(cols).equals(b.rows.select(cols))


def test_latest_interim_dir_picks_most_recent(tmp_path, syn):
    old = _write_interim(tmp_path / "a", syn.prices, h="a")
    new = _write_interim(tmp_path / "b", syn.prices, h="b")
    m = json.loads((old / ib.MANIFEST_FILE).read_text(encoding="utf8"))
    m["built_at"] = "2026-01-01T00:00:00+00:00"
    (old / ib.MANIFEST_FILE).write_text(json.dumps(m), encoding="utf8")
    assert ib.latest_interim_dir(tmp_path) == new
    with pytest.raises(FileNotFoundError):
        ib.latest_interim_dir(tmp_path / "vacio")


def test_check_freshness_weekday_arithmetic():
    fri, mon = D(2026, 11, 27), D(2026, 11, 30)
    assert ib.check_freshness(fri, mon, 3) == 1
    assert ib.check_freshness(fri, fri, 0) == 0
    with pytest.raises(ib.BlockedError):
        ib.check_freshness(D(2026, 11, 20), D(2026, 11, 30), 3)


def test_config_loads():
    s = ib.Settings.load()
    assert s.horizons == (30, 90, 182, 365) and s.max_stale_weekdays == 3 and s.min_names == 10
