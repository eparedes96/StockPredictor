"""Pruebas unitarias de las features de fundamentales (FS-4, ADR 0057)."""

import datetime as dt
import math

import polars as pl
import pytest

from stockpredictor.features import fundamentals as ff

D = dt.date


def aligned(**over):
    """Una fila alineada válida (empresa no financiera) con valores sobrescribibles."""
    base = {
        "company_id": "a", "date": D(2021, 10, 1), "has_report": True, "is_stale": False,
        "days_since_report": 30,
        "net_income_ttm": 10.0, "net_income_ttm_1y_ago": 8.0,
        "revenue_ttm": 100.0, "revenue_ttm_1y_ago": 80.0, "operating_cash_flow_ttm": 16.0,
        "total_assets_t0": 220.0, "total_assets_t6": 200.0, "total_assets_t12": 180.0,
        "equity_t0": 120.0, "equity_t6": 100.0, "equity_t12": 80.0,
        "financial_debt_t0": 55.0,
    }  # fmt: skip
    for c in ff.REQUIRED_INPUT:
        if c.endswith("_status"):
            base[c] = "ok"
    base.update(over)
    return pl.DataFrame([base])


def feats(fin=(), **over):
    return ff.fundamental_features(aligned(**over), set(fin)).row(0, named=True)


def test_formulas_with_three_balance_average():
    r = feats()
    assert r["roe_ttm"] == pytest.approx(10 / 100)  # media(120, 100, 80)
    assert r["roa_ttm"] == pytest.approx(10 / 200)  # media(220, 200, 180)
    assert r["net_margin_ttm"] == pytest.approx(0.10)
    assert r["debt_to_assets"] == pytest.approx(55 / 220)
    assert r["revenue_growth_yoy"] == pytest.approx(100 / 80 - 1)
    assert r["net_income_growth_yoy"] == pytest.approx((10 - 8) / 8)
    assert r["accruals_to_assets"] == pytest.approx((10 - 16) / 200)
    assert r["days_since_report"] == 30.0
    assert (r["avg_n_equity"], r["avg_n_assets"]) == (3, 3)
    assert all(r[c] == "ok" for c in ff.STATUS_COLUMNS)


def test_average_falls_back_to_available_balances():
    r = feats(equity_t6=None, equity_t12=None, total_assets_t12=None)
    assert r["roe_ttm"] == pytest.approx(10 / 120)
    assert r["roa_ttm"] == pytest.approx(10 / 210)
    assert (r["avg_n_equity"], r["avg_n_assets"]) == (1, 2)


@pytest.mark.parametrize(
    ("over", "feature"),
    [
        ({"equity_t0": -5.0, "equity_t6": -5.0, "equity_t12": -5.0}, "roe_ttm"),
        ({"total_assets_t0": 0.0, "total_assets_t6": 0.0, "total_assets_t12": 0.0}, "roa_ttm"),
        ({"revenue_ttm": 0.0}, "net_margin_ttm"),
        ({"revenue_ttm_1y_ago": -1.0}, "revenue_growth_yoy"),
        ({"net_income_ttm_1y_ago": 0.0}, "net_income_growth_yoy"),
    ],
)
def test_non_positive_denominator_is_null_plus_status_never_inf(over, feature):
    r = feats(**over)
    assert r[feature] is None
    assert r[f"{feature}_status"] == ff.ST_DENOMINATOR
    assert all(v is None or math.isfinite(v) for k, v in r.items() if k in ff.FEATURE_NAMES)


def test_negative_base_growth_uses_absolute_value():
    r = feats(net_income_ttm=-4.0, net_income_ttm_1y_ago=-8.0)
    assert r["net_income_growth_yoy"] == pytest.approx((-4 + 8) / 8)


def test_input_status_is_propagated_with_priority():
    r = feats(
        net_income_ttm=None,
        net_income_ttm_status="extraction_error",
        revenue_ttm_status="not_applicable",
    )
    assert r["roe_ttm"] is None and r["roe_ttm_status"] == "extraction_error"
    assert r["net_margin_ttm_status"] == "not_applicable"
    assert r["debt_to_assets_status"] == "ok"


def test_missing_value_with_ok_status_is_not_reported():
    r = feats(financial_debt_t0=None)
    assert r["debt_to_assets"] is None and r["debt_to_assets_status"] == "not_reported"


def test_financial_entities_only_own_feature_set():
    r = feats(fin=["a"])
    for f in ff.FINANCIAL_FEATURES:
        assert r[f] is not None and r[f"{f}_status"] == "ok"
    for f in set(ff.FEATURE_NAMES) - set(ff.FINANCIAL_FEATURES):
        assert r[f] is None and r[f"{f}_status"] == ff.ST_NOT_APPLICABLE
    assert r["is_financial"] is True


def test_no_report_and_stale():
    nr = feats(has_report=False, days_since_report=None, net_income_ttm=None)
    assert nr["roe_ttm_status"] == ff.ST_NO_REPORT and nr["days_since_report"] is None
    assert nr["days_since_report_status"] == ff.ST_NO_REPORT
    st = feats(is_stale=True, days_since_report=500, net_income_ttm=None)
    assert st["roe_ttm"] is None and st["roe_ttm_status"] == ff.ST_STALE
    assert st["days_since_report"] == 500.0


def test_missing_columns_fail():
    with pytest.raises(ValueError, match="faltan columnas"):
        ff.fundamental_features(aligned().drop("equity_t0"), set())


def test_spec_matches_preregistration_and_has_no_valuation():
    spec = ff.load_spec()
    assert tuple(spec["features"]) == ff.FEATURE_NAMES
    assert spec["valuation_features"] == "disabled"
    forbidden = {"pe", "pb", "ps", "dividend_yield", "market_cap", "sector"}
    assert not forbidden & {f.lower() for f in ff.OUTPUT_COLUMNS}
