"""Pruebas unitarias de la alineación de fundamentales (FS-3, ADR 0056)."""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.transform import fundamentals as fu

D = dt.date
PARAMS = fu.AlignParams(max_staleness_days=400)


def sessions(start=None, end=None):
    start, end = start or D(2019, 1, 1), end or D(2023, 12, 31)
    days = pl.date_range(start, end, "1d", eager=True)
    return days.filter(days.dt.weekday() <= 5).to_list()


def rows(company, scope, period, concept, values):
    """``values``: lista de (version, valor, available_at, estado)."""
    start, end, ptype = period
    return [
        {
            "company_id": company,
            "scope": scope,
            "concept": concept,
            "version": ver,
            "value": val,
            "value_status": st,
            "available_at": av,
            "available_at_estimated": False,
            "is_test_data": False,
            "period_start": start,
            "period_end": end,
            "period_type": ptype,
        }
        for ver, val, av, st in values
    ]


H1_20 = (D(2020, 1, 1), D(2020, 6, 30), "half_year")
FY_20 = (D(2020, 1, 1), D(2020, 12, 31), "year")
H1_21 = (D(2021, 1, 1), D(2021, 6, 30), "half_year")
FY_21 = (D(2021, 1, 1), D(2021, 12, 31), "year")
FY_19 = (D(2019, 1, 1), D(2019, 12, 31), "year")
H1_19 = (D(2019, 1, 1), D(2019, 6, 30), "half_year")


def table(extra=()):
    r = []
    ok = "ok"
    for per, av, val in [
        (H1_19, D(2019, 9, 2), 40.0),
        (FY_19, D(2020, 3, 2), 100.0),
        (H1_20, D(2020, 9, 1), 60.0),
        (FY_20, D(2021, 3, 1), 130.0),
        (H1_21, D(2021, 9, 1), 80.0),
    ]:
        r += rows("a", "consolidated", per, "net_income", [(0, val, av, ok)])
        r += rows("a", "consolidated", per, "total_assets", [(0, val * 10, av, ok)])
    for e in extra:
        r += e
    return pl.DataFrame(r, schema_overrides={"value": pl.Float64})


def align(rep, dates, params=PARAMS):
    keys = pl.DataFrame({"company_id": ["a"] * len(dates), "date": dates})
    return fu.align_fundamentals(rep, keys, sessions(), params).sort("date")


def test_effective_date_is_next_session_never_same_day():
    s = sessions()
    av = pl.Series("x", [D(2020, 9, 1), D(2020, 9, 4), D(2023, 12, 29), D(2030, 1, 1)])
    out = fu.effective_dates(av, s).to_list()
    assert out == [D(2020, 9, 2), D(2020, 9, 7), None, None]  # viernes -> lunes; fuera -> nulo


def test_not_visible_on_publication_day_visible_next_session():
    out = align(table(), [D(2020, 9, 1), D(2020, 9, 2)])
    assert out["report_period_end"].to_list() == [D(2019, 12, 31), D(2020, 6, 30)]


def test_ttm_semiannual_formula_and_year_anchor():
    out = align(table(), [D(2020, 9, 2), D(2021, 3, 2), D(2021, 9, 2)])
    # H1-20: FY19 + H1-20 - H1-19 = 100 + 60 - 40
    assert out["net_income_ttm"].to_list() == [120.0, 130.0, 130.0 + 80.0 - 60.0]
    assert out["net_income_ttm_status"].to_list() == ["ok"] * 3
    assert out["total_assets_t0"].to_list() == [600.0, 1300.0, 800.0]
    assert out["total_assets_t6"][2] == 1300.0
    assert out["total_assets_t12"][2] == 600.0  # H1-20


def test_ttm_one_year_ago_and_insufficient_history():
    out = align(table(), [D(2020, 9, 2), D(2021, 9, 2)])
    # primer ancla: falta el semestre previo de hace un año -> historia insuficiente
    assert out["net_income_ttm_1y_ago_status"][0] == "insufficient_history"
    assert out["net_income_ttm_1y_ago"][0] is None
    # H1-21: TTM de hace un año = TTM de H1-20 = 120
    assert out["net_income_ttm_1y_ago"][1] == 120.0


def test_ttm_missing_component_is_null_with_status():
    rep = table().filter(pl.col("period_end") != D(2019, 6, 30))
    out = align(rep, [D(2020, 9, 2)])
    assert out["net_income_ttm"][0] is None
    assert out["net_income_ttm_status"][0] == "insufficient_history"
    assert out["total_assets_t0"][0] == 600.0  # el saldo no necesita TTM


def test_nulls_keep_their_reason():
    na = rows("a", "consolidated", H1_21, "revenue", [(0, None, D(2021, 9, 1), "not_applicable")])
    err = rows(
        "a", "consolidated", FY_20, "revenue", [(0, None, D(2021, 3, 1), "extraction_error")]
    )
    out = align(table([na, err]), [D(2021, 3, 2), D(2021, 9, 2)])
    assert out["revenue_ttm_status"].to_list() == ["extraction_error", "not_applicable"]
    assert out["revenue_ttm"].to_list() == [None, None]


def test_restatement_enters_only_from_its_own_available_at():
    restated = rows("a", "consolidated", FY_20, "net_income", [(1, 150.0, D(2021, 9, 1), "ok")])
    out = align(table([restated]), [D(2021, 3, 2), D(2021, 9, 1), D(2021, 9, 2)])
    assert out["net_income_ttm"].to_list()[:2] == [130.0, 130.0]  # versión original vigente
    # desde la sesión siguiente: H1-21 (80) + FY20 reexpresado (150) - H1-20 (60)
    assert out["net_income_ttm"][2] == 170.0
    first = align(table([restated]), [D(2021, 9, 2)], fu.AlignParams(400, "first_release"))
    assert first["net_income_ttm"][0] == 150.0 - 150.0 + 130.0 + 80.0 - 60.0


def test_staleness_nulls_values_and_flags():
    out = align(table(), [D(2021, 9, 2), D(2022, 10, 31)])
    assert out["is_stale"].to_list() == [False, True]
    assert out["net_income_ttm"][1] is None and out["net_income_ttm_status"][1] == "stale"
    assert out["days_since_report"][1] == (D(2022, 10, 31) - D(2021, 9, 1)).days


def test_consolidated_preferred_individual_fallback():
    ind = rows("a", "individual", H1_21, "net_income", [(0, 5.0, D(2021, 9, 1), "ok")])
    ind += rows("a", "individual", FY_20, "net_income", [(0, 7.0, D(2021, 3, 1), "ok")])
    out = align(table([ind]), [D(2021, 9, 2)])
    assert out["scope_used"][0] == "consolidated" and not out["scope_fallback"][0]
    only_ind = pl.DataFrame(ind, schema_overrides={"value": pl.Float64})
    out2 = align(only_ind, [D(2021, 9, 2)])
    assert out2["scope_used"][0] == "individual" and out2["scope_fallback"][0]


def test_no_report_before_first_publication():
    out = align(table(), [D(2019, 6, 3)])
    assert not out["has_report"][0] and out["scope_used"][0] is None
    assert out["net_income_ttm"][0] is None


def test_non_nominal_duration_is_insufficient():
    odd = (D(2021, 1, 1), D(2021, 9, 30), "half_year")  # 9 meses
    rep = table().filter(pl.col("period_end") != D(2021, 6, 30))
    rep = pl.concat(
        [
            rep,
            pl.DataFrame(
                rows("a", "consolidated", odd, "net_income", [(0, 9.0, D(2021, 11, 1), "ok")]),
                schema_overrides={"value": pl.Float64},
            ),
        ],
        how="diagonal_relaxed",
    )
    out = align(rep, [D(2021, 11, 2)])
    assert out["net_income_ttm_status"][0] == "insufficient_history"


def test_test_data_rejected_unless_allowed():
    rep = table().with_columns(pl.lit(True).alias("is_test_data"))
    with pytest.raises(ValueError):
        align(rep, [D(2021, 9, 2)])
    assert align(rep, [D(2021, 9, 2)], fu.AlignParams(400, allow_test_data=True)).height == 1
