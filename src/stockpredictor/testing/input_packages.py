"""Paquetes de entrada sintéticos para probar la ingesta y el validador (ADR 0062)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.intake import ingest

D = dt.date
START = dt.date(2000, 1, 3)


def manifest(profile: str = "P-TECH") -> dict:
    return {
        "contract_version": "1",
        "package_id": "t",
        "as_of": "2026-12-01",
        "market_id": "XMAD",
        "index_id": "ibex35",
        "currency": "EUR",
        "calendar_id": "XMAD",
        "is_test_data": True,
        "tables": {},
        "provenance": {
            "membership_reconstructed": True,
            "available_at_origin": "source",
            "has_verified_close_raw": False,
        },
    }


def membership() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": ["es_a", "es_b"],
            "index_id": ["ibex35", "ibex35"],
            "valid_from": [D(2000, 1, 3), D(2000, 1, 3)],
            "valid_to": [None, D(2010, 6, 30)],
            "source": ["manual", "manual"],
            "announcement_date": [None, None],
            "effective_date": [None, None],
            "is_reconstructed": [None, None],
            "confidence": [None, None],
        },
        schema_overrides={
            "valid_to": pl.Date, "announcement_date": pl.Date, "effective_date": pl.Date,
            "is_reconstructed": pl.Boolean, "confidence": pl.String,
        },
    )  # fmt: skip


def companies() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": ["es_a", "es_b"], "market_id": ["XMAD", "XMAD"],
            "currency": ["EUR", "EUR"], "isin": [None, None], "name": [None, None],
            "listing_date": [None, None], "delisting_date": [None, None],
            "delisting_reason": [None, None], "is_financial": [False, False],
            "sector": [None, None],
            "sector_valid_from": [None, None],
        },
        schema_overrides={
            "isin": pl.String, "name": pl.String, "listing_date": pl.Date,
            "delisting_date": pl.Date, "delisting_reason": pl.String, "sector": pl.String,
            "is_financial": pl.Boolean, "sector_valid_from": pl.Date,
        },
    )  # fmt: skip


def prices() -> pl.DataFrame:
    rows = []
    for cid in ("es_a", "es_b"):
        for i, day in enumerate([D(2024, 1, 2), D(2024, 1, 3), D(2024, 1, 4)]):
            rows.append(
                {
                    "company_id": cid, "date": day, "adj_close": 10.0 + i,
                    "close_split_adjusted": 11.0 + i, "volume": 1000 + i, "close_raw": None,
                    "open": 10.5, "high": 12.0 + i, "low": 9.5, "price_quality": "adj_only",
                    "source": "manual", "snapshot_id": "t", "is_test_data": True,
                }
            )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"close_raw": pl.Float64, "volume": pl.Int64})


def fundamentals(**over: object) -> pl.DataFrame:
    base = {
        "company_id": "es_a", "scope": "consolidated", "period_end": D(2023, 12, 31),
        "period_type": "year", "concept": "revenue", "version": 0, "value": 100.0,
        "value_status": "ok", "currency": "EUR", "available_at": D(2024, 2, 20),
        "available_at_estimated": False, "first_release_value": None, "is_restated": False,
        "is_test_data": True,
    }  # fmt: skip
    base.update(over)
    return pl.DataFrame([base], schema_overrides={"first_release_value": pl.Float64})


def shares_row(**over: object) -> pl.DataFrame:
    """Una fila de ``shares_outstanding`` válida (ADR 0065); ``over`` sustituye campos."""
    base: dict[str, Any] = {
        "company_id": "es_a", "available_at": D(2024, 2, 20), "shares": 1_000_000.0,
        "as_of_date": D(2023, 12, 31), "shares_source": "capital_over_nominal",
        "nominal_value": 0.5, "capital_value": 500_000.0, "available_at_estimated": False,
        "is_test_data": True,
    }  # fmt: skip
    base.update(over)
    return pl.DataFrame(
        [base],
        schema_overrides={
            "as_of_date": pl.Date, "shares_source": pl.String, "nominal_value": pl.Float64,
            "capital_value": pl.Float64, "available_at_estimated": pl.Boolean,
        },
    )  # fmt: skip


def verification_row(**over: object) -> pl.DataFrame:
    """Una fila de ``verification_points`` válida; ``over`` sustituye campos."""
    base: dict[str, Any] = {
        "kind": "close_raw", "company_id": "es_a", "date": D(2024, 1, 3), "value": 11.0,
        "date_value": None, "source": "hecho relevante", "source_ref": "CNMV 123",
        "source_independent_of": "yahoo",
    }  # fmt: skip
    base.update(over)
    return pl.DataFrame(
        [base], schema_overrides={"date_value": pl.Date, "value": pl.Float64}
    )  # fmt: skip


def build(
    tmp: Path, tables: dict[str, pl.DataFrame] | None = None, profile: str = "P-TECH"
) -> Path:
    t = {"index_membership": membership(), "companies": companies(), "prices_daily": prices()}
    t.update(tables or {})
    ingest.write_package(tmp, manifest(profile), t, profile)
    return tmp


def long_package(
    tmp: Path,
    n_companies: int = 12,
    years: float = 26.0,
    n_exits: int = 4,
    exits_have_prices: bool = True,
    start: dt.date = START,
    seed: int = 7,
    profile: str = "P-TECH",
    extra: dict[str, pl.DataFrame] | None = None,
    index_id: str = "ibex35",
    provenance_extra: dict[str, Any] | None = None,
    **manifest_over: object,
) -> Path:
    """Paquete largo y limpio (caminata aleatoria con volumen): base de los tests de veredicto."""
    import numpy as np

    rng = np.random.default_rng(seed)
    days = pl.date_range(start, start + dt.timedelta(days=round(365.25 * years)), "1d", eager=True)
    days = days.filter(days.dt.weekday() <= 5)
    ids = [f"es_{i:02d}" for i in range(n_companies)]
    exit_ids = ids[:n_exits]
    exit_day = start + dt.timedelta(days=round(365.25 * years * 0.5))
    rows = []
    for cid in ids:
        dts = days
        if cid in exit_ids and exits_have_prices:
            dts = days.filter(days <= exit_day)
        elif cid in exit_ids:
            dts = days.filter(days <= exit_day).head(0)
        if dts.len() == 0:
            continue
        p = 10.0 * np.exp(np.cumsum(rng.normal(0, 0.01, dts.len())))
        rows.append(
            pl.DataFrame(
                {
                    "company_id": cid,
                    "date": dts,
                    "adj_close": p,
                    "close_split_adjusted": p * 1.1,
                    "volume": rng.integers(1000, 5000, dts.len()),
                    "close_raw": None,
                    "open": p,
                    "high": p * 1.2,
                    "low": p * 0.8,
                    "price_quality": "adj_only",
                    "source": "manual",
                    "snapshot_id": "t",
                    "is_test_data": False,
                },
                schema_overrides={"close_raw": pl.Float64, "volume": pl.Int64},
            )
        )
    prices_df = pl.concat(rows)
    valid_to = [exit_day if c in exit_ids else None for c in ids]
    mem = pl.DataFrame(
        {
            "company_id": ids, "index_id": index_id, "valid_from": start, "valid_to": valid_to,
            "source": "manual", "announcement_date": None, "effective_date": None,
            "is_reconstructed": None, "confidence": None,
        },
        schema_overrides={
            "valid_to": pl.Date, "announcement_date": pl.Date, "effective_date": pl.Date,
            "is_reconstructed": pl.Boolean, "confidence": pl.String,
        },
    )  # fmt: skip
    comp = companies().head(0)
    comp = pl.concat(
        [
            comp,
            pl.DataFrame(
                {"company_id": ids, "market_id": "XMAD", "currency": "EUR"}, schema_overrides={}
            )
            .with_columns(
                [
                    pl.lit(None, dtype=t).alias(c)
                    for c, t in comp.schema.items()
                    if c not in ("company_id", "market_id", "currency", "is_financial")
                ]
                + [pl.lit(False).alias("is_financial")]
            )
            .select(comp.columns),
        ]
    )
    last = days[-1]
    m: dict[str, Any] = {
        **manifest(profile), "is_test_data": False, "as_of": str(last), "index_id": index_id,
        **manifest_over,
    }  # fmt: skip
    m["provenance"] = {
        **m["provenance"], "membership_reconstructed": False, **(provenance_extra or {})
    }  # fmt: skip
    tables = {
        "index_membership": mem,
        "companies": comp,
        "prices_daily": prices_df,
        **(extra or {}),
    }
    ingest.write_package(tmp, m, tables, profile)
    return tmp


def long_fundamentals(
    n_companies: int = 40,
    years: float = 26.0,
    start: dt.date = START,
    estimated: bool = False,
    seed: int = 11,
) -> pl.DataFrame:
    """Cifras semestrales de ``revenue`` con retrasos variables (20 a 60 días)."""
    import numpy as np

    rng = np.random.default_rng(seed)
    ids = [f"es_{i:02d}" for i in range(n_companies)]
    ends = []
    y = start.year
    limit = start + dt.timedelta(days=round(365.25 * years) - 70)  # caben los retrasos
    while dt.date(y, 6, 30) < limit:
        ends += [e for e in (dt.date(y, 6, 30), dt.date(y, 12, 31)) if e < limit]
        y += 1
    rows = []
    for cid in ids:
        for e in ends:
            delay = int(rng.integers(20, 61))
            av = e + dt.timedelta(days=delay)
            rows.append(
                fundamentals(
                    company_id=cid,
                    period_end=e,
                    available_at=av,
                    available_at_estimated=estimated,
                    is_test_data=False,
                )  # fmt: skip
            )
    return pl.concat(rows)


def val_tables(
    base: Path,
    n_points: int = 40,
    split_company: str = "es_08",
    financial_ids: tuple[str, ...] = ("es_05",),
    seed: int = 3,
) -> dict[str, pl.DataFrame]:
    """Tablas P-VAL coherentes para un paquete largo ya escrito en ``base`` (ADR 0065).

    Acciones constantes por empresa salvo ``split_company``, que hace un split 2:1 a mitad de vida
    (acciones, cierre real y evento coherentes); capital = acciones × nominal 0,5; cifras
    semestrales y anuales con ``revenue``, ``net_income`` y ``equity``; dividendos anuales; puntos
    de verificación sobre el propio ``close_raw`` (fuente "independiente")."""
    import numpy as np

    rng = np.random.default_rng(seed)
    px = pl.read_parquet(base / "prices_daily.parquet")
    comp = pl.read_parquet(base / "companies.parquet")
    ids = comp["company_id"].to_list()
    d0, d1 = px["date"].min(), px["date"].max()
    assert isinstance(d0, dt.date) and isinstance(d1, dt.date)
    ex = d0 + (d1 - d0) // 2
    ex = next(d for d in px["date"].unique().sort().to_list() if d >= ex)
    factor = (
        pl.when((pl.col("company_id") == split_company) & (pl.col("date") < ex))
        .then(2.0)
        .otherwise(1.0)
    )
    px = px.with_columns(
        (pl.col("close_split_adjusted") * factor).alias("close_raw"),
        pl.lit("observed").alias("close_raw_origin"),
        pl.lit("raw_verified").alias("price_quality"),
    )
    ev_rows: list[dict[str, Any]] = [
        {
            "company_id": split_company,
            "date": ex,
            "event_kind": "split",
            "ratio": 2.0,
            "amount": None,
        }
    ]
    for cid in ids:
        last = px.filter(pl.col("company_id") == cid)["date"].max()
        assert isinstance(last, dt.date)
        for y in range(d0.year, d1.year + 1):
            day = dt.date(y, 6, 15)
            if d0 < day < last:
                ev_rows.append(
                    {
                        "company_id": cid,
                        "date": day,
                        "event_kind": "dividend",
                        "ratio": None,
                        "amount": 0.2,
                    }
                )
    events = pl.DataFrame(ev_rows, schema_overrides={"ratio": pl.Float64, "amount": pl.Float64})
    # --- fundamentales y acciones, por informe
    fund_rows, sh_rows = [], []
    for ci, cid in enumerate(ids):
        last = px.filter(pl.col("company_id") == cid)["date"].max()
        assert isinstance(last, dt.date)
        base_shares = 1_000_000.0 * (ci + 1)
        for y in range(d0.year, d1.year):
            for ptype, pend in (("half_year", dt.date(y, 6, 30)), ("year", dt.date(y, 12, 31))):
                av = pend + dt.timedelta(days=int(rng.integers(20, 61)))
                if av >= last or av >= d1:
                    continue
                for concept, val in (("revenue", 500.0), ("net_income", 50.0), ("equity", 250.0)):
                    fund_rows.append(
                        {
                            "company_id": cid, "scope": "consolidated", "period_end": pend,
                            "period_type": ptype, "concept": concept, "version": 0,
                            "value": val + (ci + y) % 11, "value_status": "ok",
                            "currency": "EUR", "available_at": av,
                            "available_at_estimated": False, "first_release_value": None,
                            "is_restated": False, "is_test_data": False,
                        }
                    )  # fmt: skip
                n = base_shares * (2.0 if (cid == split_company and pend >= ex) else 1.0)
                sh_rows.append(
                    {
                        "company_id": cid, "available_at": av, "shares": n, "as_of_date": pend,
                        "shares_source": "capital_over_nominal", "nominal_value": 0.5,
                        "capital_value": n * 0.5, "available_at_estimated": False,
                        "is_test_data": False,
                    }
                )  # fmt: skip
    fund = pl.DataFrame(fund_rows, schema_overrides={"first_release_value": pl.Float64})
    sh = pl.DataFrame(sh_rows, schema_overrides={"as_of_date": pl.Date})
    comp = comp.with_columns(pl.col("company_id").is_in(list(financial_ids)).alias("is_financial"))
    # --- puntos de verificación: cierres reales repartidos por empresas y fechas
    pool = px.filter(pl.col("close_raw").is_not_null()).sort("company_id", "date")
    pick = rng.choice(pool.height, size=min(n_points, pool.height), replace=False)
    pts = pool[sorted(int(i) for i in pick)].select(
        pl.lit("close_raw").alias("kind"), "company_id", "date", pl.col("close_raw").alias("value")
    )
    pts = pts.with_columns(
        pl.lit(None, dtype=pl.Date).alias("date_value"),
        pl.lit("boletín independiente").alias("source"),
        pl.lit("ref-1").alias("source_ref"),
        pl.lit("otra fuente").alias("source_independent_of"),
    )
    return {
        "prices_daily": px,
        "companies": comp,
        "price_adjustment_events": events,
        "fundamentals_reported": fund,
        "shares_outstanding": sh,
        "verification_points": pts,
    }


def val_package(
    tmp: Path,
    n_companies: int = 16,
    years: float = 14.0,
    n_exits: int = 3,
    index_id: str = "fictx",
    n_points: int = 40,
    mutate: Any = None,
    provenance: dict[str, Any] | None = None,
    **kw: Any,
) -> Path:
    """Paquete P-VAL sintético y válido (``fictx``); ``mutate(tables)`` altera las tablas antes de
    escribir (para provocar cada fallo)."""
    import shutil

    base = tmp.parent / (tmp.name + "_base")
    long_package(
        base, n_companies=n_companies, years=years, n_exits=n_exits, index_id=index_id,
        is_test_data=False, **kw,
    )  # fmt: skip
    tables = val_tables(base, n_points=n_points)
    shutil.rmtree(base)
    if mutate is not None:
        mutate(tables)
    prov = {
        "close_raw_origin_mix": "observed", "shares_origin": "capital_over_nominal",
        "has_verified_close_raw": True, **(provenance or {}),
    }  # fmt: skip
    return long_package(
        tmp, n_companies=n_companies, years=years, n_exits=n_exits, index_id=index_id,
        is_test_data=False, profile="P-VAL", extra=tables,
        provenance_extra=prov, **kw,
    )  # fmt: skip
