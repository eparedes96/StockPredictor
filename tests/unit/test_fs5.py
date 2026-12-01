# ruff: noqa: E501
"""Pruebas de la ablación FS-5: Holm, deflación, veredicto y tabla de fundamentales (FS-6)."""

import datetime as dt
import json

import polars as pl
import pytest

from stockpredictor.dataset import fundamentals as dfu
from stockpredictor.evaluation import fs5_report
from stockpredictor.evaluation import multiplicity as mp
from stockpredictor.evaluation.preregistration import load_phase2
from stockpredictor.features import fundamentals as ff
from stockpredictor.training import fs5

DATES = [dt.date(2020, 1, 3), dt.date(2020, 1, 10)]


def feats_frame(dates, n):
    rows = []
    for di, d in enumerate(dates):
        for i in range(n):
            r = {"company_id": f"c{i}", "date": d, "is_financial": False}
            for f in ff.FEATURE_NAMES:
                r[f] = float((i * 7 + di) % n)
                r[f"{f}_status"] = "ok"
            rows.append(r)
    return pl.DataFrame(rows, schema_overrides={f: pl.Float64 for f in ff.FEATURE_NAMES})


def base_dataset(feats):
    return feats.select("company_id", "date")


def test_holm_two_tests():
    adj = mp.holm_adjust([0.03, 0.01])
    assert adj == pytest.approx([0.03, 0.02])
    assert mp.holm_adjust([0.04, 0.04]) == pytest.approx([0.08, 0.08])


def test_holm_monotone_and_capped_and_nan_is_one():
    assert mp.holm_adjust([float("nan"), 0.6]) == pytest.approx([1.0, 1.0])
    adj = mp.holm_adjust([0.001, 0.02, 0.5])
    assert adj == pytest.approx([0.003, 0.04, 0.5])


def test_bonferroni_by_hashes():
    assert mp.bonferroni_by_hashes(0.01, 7) == pytest.approx(0.07)
    assert mp.bonferroni_by_hashes(0.5, 7) == 1.0


def _run(h, p, diff, net):
    key = "pred_ridge_price_fund_vs_low_vol_60"
    return {
        "meta": {"trials_at_horizon_after_run": 7},
        "results": {
            "contrasts": {
                key: {
                    "bootstrap": {"p": p}, "subsample": {"p_primary": p, "mean_ic": diff},
                    "mean_diff_all_dates": diff, "mde": 0.05, "label": "x",
                }
            },
            "net": {"signals": {"pred_ridge_price_fund": {"today/mid": {"ann_diff_vs_reference": net}}}},
        },
    }  # fmt: skip


def test_verdict_requires_holm_and_positive_diffs():
    block = load_phase2()
    fail = fs5_report.family({90: _run(90, 0.04, 0.02, 0.01), 365: _run(365, 0.5, 0.0, 0.0)}, block)
    # p 0,04 con 2 contrastes: Holm 0,08 > 0,05 => no rechaza
    assert not fail[0]["holm_rejects"] and fs5_report.verdict(fail, block).startswith("los fund")
    ok = fs5_report.family({90: _run(90, 0.01, 0.02, 0.01), 365: _run(365, 0.5, 0.0, 0.0)}, block)
    assert ok[0]["meets"] and fs5_report.verdict(ok, block) == "consistente, no confirmado"
    neg_net = fs5_report.family({90: _run(90, 0.01, 0.02, -0.01), 365: _run(365, 0.5, 0, 0)}, block)
    assert not neg_net[0]["meets"]


def test_candidate_columns_sizes():
    block = load_phase2()
    assert len(dfu.candidate_columns(block, "ridge_price")) == 8
    assert len(dfu.candidate_columns(block, "ridge_fund")) == 8
    assert len(dfu.candidate_columns(block, "ridge_price_fund")) == 16


def test_ols_stats_recovers_beta():
    x = pl.Series([0.01, -0.02, 0.03, 0.0, 0.02, -0.01]).to_numpy()
    s = fs5._ols_stats(2.0 * x + 0.001, x)
    assert s["beta"] == pytest.approx(2.0) and s["r2"] == pytest.approx(1.0)


def test_table_roundtrip_and_tamper_detection(tmp_path):
    f = feats_frame(DATES, 12)
    table = dfu.attach_fundamentals(base_dataset(f), f, 10).select(*dfu.KEYS, *dfu.FUND_COLUMNS)
    (tmp_path / "manifest.json").write_text(json.dumps({"dataset_hash": "x"}))
    dfu.write_table(tmp_path, table, {"fundamentals_interim_hash": "abc"})
    back, meta = dfu.read_table(tmp_path)
    assert back.height == table.height and meta["fundamentals_interim_hash"] == "abc"
    (tmp_path / dfu.FUNDAMENTALS_FILE).write_bytes(b"corrupt")
    with pytest.raises(dfu.FundamentalsAttachError):
        dfu.read_table(tmp_path)


def test_read_table_without_fundamentals_fails(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"dataset_hash": "x"}))
    with pytest.raises(dfu.FundamentalsAttachError):
        dfu.read_table(tmp_path)


def test_dates_constant():
    assert DATES[0] == dt.date(2020, 1, 3)
