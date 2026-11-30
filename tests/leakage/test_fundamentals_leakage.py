"""Tests anti-fuga de la alineación de fundamentales (FS-3, ADR 0056).

Cada test cambia datos que NO deben afectar a las filas pasadas y exige que no cambien; el último
inyecta una fuga (alinear por ``period_end``) y exige que el detector la vea.
"""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.transform import fundamentals as fu

pytestmark = pytest.mark.leakage
D = dt.date
PARAMS = fu.AlignParams(max_staleness_days=400)


def _sessions():
    days = pl.date_range(D(2018, 1, 1), D(2024, 12, 31), "1d", eager=True)
    return days.filter(days.dt.weekday() <= 5).to_list()


def _make(n_companies=4):
    """Panel sintético: dos informes por año, ancho de publicación variable, con reexpresiones."""
    out = []
    for i in range(n_companies):
        cid = f"c{i}"
        for y in range(2018, 2024):
            for scope in ("consolidated", "individual"):
                for ptype, end, av_days, mult in (
                    ("half_year", D(y, 6, 30), 50 + i, 1),
                    ("year", D(y, 12, 31), 70 + i, 2),
                ):
                    av = end + dt.timedelta(days=av_days)
                    for concept, base in (
                        ("net_income", 10.0),
                        ("total_assets", 100.0),
                        ("revenue", 50.0),
                    ):
                        out.append(
                            {
                                "company_id": cid,
                                "scope": scope,
                                "concept": concept,
                                "version": 0,
                                "value": base * mult * (1 + 0.1 * (y - 2018) + i),
                                "value_status": "ok",
                                "available_at": av,
                                "available_at_estimated": False,
                                "is_test_data": False,
                                "period_start": D(y, 1, 1),
                                "period_end": end,
                                "period_type": ptype,
                            }
                        )
                if y >= 2019 and scope == "consolidated":  # reexpresión del anual previo
                    out.append(
                        {
                            "company_id": cid,
                            "scope": scope,
                            "concept": "net_income",
                            "version": 1,
                            "value": 999.0,
                            "value_status": "ok",
                            "available_at": D(y, 8, 20),
                            "available_at_estimated": False,
                            "is_test_data": False,
                            "period_start": D(y - 1, 1, 1),
                            "period_end": D(y - 1, 12, 31),
                            "period_type": "year",
                        }
                    )
    return pl.DataFrame(out, schema_overrides={"value": pl.Float64})


def _keys(dates):
    cs = [f"c{i}" for i in range(4)]
    return pl.DataFrame({"company_id": [c for c in cs for _ in dates], "date": dates * len(cs)})


def _align(rep, dates):
    return fu.align_fundamentals(rep, _keys(dates), _sessions(), PARAMS).sort("company_id", "date")


DATES = [D(2020, 3, 2), D(2020, 8, 19), D(2020, 8, 24), D(2021, 2, 1), D(2021, 6, 1)]


def test_changing_future_filings_does_not_alter_past_rows():
    rep = _make()
    base = _align(rep, DATES)
    cut = D(2021, 1, 15)
    changed = rep.with_columns(
        pl.when(pl.col("available_at") > cut)
        .then(pl.col("value") * 13.7 + 5)
        .otherwise(pl.col("value"))
        .alias("value"),
    )
    after = _align(changed, DATES)
    past = pl.col("date") < cut
    assert base.filter(past).equals(after.filter(past))
    assert not base.filter(~past).equals(after.filter(~past))  # el cambio sí afecta al futuro


def test_removing_future_filings_does_not_alter_past_rows():
    rep = _make()
    base = _align(rep, DATES)
    cut = D(2021, 1, 15)
    trimmed = rep.filter(pl.col("available_at") <= cut)
    after = _align(trimmed, DATES)
    past = pl.col("date") <= cut
    assert base.filter(past).equals(after.filter(past))


def test_filing_published_on_a_day_is_not_visible_that_day():
    rep = _make()
    pub = D(2019, 12, 31) + dt.timedelta(days=70)  # anual 2019 de c0
    on_day = _align(rep, [pub - dt.timedelta(days=1), pub, pub + dt.timedelta(days=1)]).filter(
        pl.col("company_id") == "c0"
    )
    ends = on_day["report_period_end"].to_list()
    assert ends[1] == D(2019, 6, 30)  # el día de publicación aún manda el informe anterior
    assert ends[2] == D(2019, 12, 31)  # sesión siguiente


def test_restatement_does_not_change_value_known_before_its_publication():
    rep = _make()
    before = D(2020, 8, 19)  # la reexpresión de 2020 sale el 2020-08-20
    # sin las reexpresiones posteriores a ``before``: las anteriores sí son conocidas
    plain = rep.filter((pl.col("version") == 0) | (pl.col("available_at") <= before))
    a = _align(rep, [before]).select("company_id", "net_income_ttm", "net_income_ttm_1y_ago")
    b = _align(plain, [before]).select("company_id", "net_income_ttm", "net_income_ttm_1y_ago")
    assert a.equals(b)
    after = D(2020, 8, 24)
    plain_after = rep.filter(pl.col("version") == 0)
    c = _align(rep, [after])["net_income_ttm"].to_list()
    d = _align(plain_after, [after])["net_income_ttm"].to_list()
    assert c != d  # desde su fecha sí entra


def test_future_period_with_earlier_period_end_but_later_availability_is_unknown():
    # Un informe cuyo cierre es anterior pero se publica tarde no puede usarse antes de publicarse.
    rep = _make()
    late = rep.with_columns(
        pl.when((pl.col("period_end") == D(2020, 12, 31)) & (pl.col("period_type") == "year"))
        .then(pl.lit(D(2022, 6, 1)))
        .otherwise(pl.col("available_at"))
        .alias("available_at")
    )
    out = _align(late, [D(2021, 5, 3)])
    assert D(2020, 12, 31) not in out["report_period_end"].to_list()


def test_detector_catches_join_by_period_end_leak():
    """Control positivo: una alineación por ``period_end`` sí cambia pasado al cambiar el futuro."""
    rep = _make()
    leaky = rep.with_columns(pl.col("period_end").alias("available_at"))
    base = _align(leaky, DATES)
    honest = _align(rep, DATES)
    assert not base.equals(honest)
    # con la fuga, el 2020-03-02 ya "conoce" el cierre de 2019-12-31 (aún sin publicar)
    leaked = base.filter((pl.col("company_id") == "c0") & (pl.col("date") == D(2020, 3, 2)))
    clean = honest.filter((pl.col("company_id") == "c0") & (pl.col("date") == D(2020, 3, 2)))
    assert leaked["report_period_end"][0] > clean["report_period_end"][0]
