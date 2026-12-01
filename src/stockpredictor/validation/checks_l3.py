"""L3: coherencia entre tablas (identidad, membresía frente a precios, calendario, huecos).

Devuelve hallazgos y ``metrics``: la cobertura que L5 compara con los umbrales. Solo polars.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import polars as pl

from stockpredictor.validation.findings import ERROR, INFO, WARNING, Finding, examples_from


def _f(
    code: str,
    sev: str,
    table: str,
    msg: str,
    vals: list[Any] | None = None,
    fix: str = "",
    count: int | None = None,
) -> Finding:
    vals = vals or []
    return Finding(
        "L3",
        code,
        sev,
        table,
        msg,
        count=count if count is not None else max(len(vals), 1),
        examples=examples_from(vals),
        fix=fix,
    )


def sessions_of(tables: dict[str, pl.DataFrame]) -> tuple[pl.DataFrame, bool]:
    """Tabla ``date, idx`` de sesiones y si vino del calendario aportado (True) o se derivó."""
    if "calendar" in tables:
        s = tables["calendar"].filter(pl.col("is_session")).select("date").unique().sort("date")
        return s.with_row_index("idx"), True
    px = tables["prices_daily"]
    per_day = px.group_by("date").agg(pl.col("company_id").n_unique().alias("n"))
    med = float(per_day.select(pl.col("n").median()).item() or 1)
    s = per_day.filter(pl.col("n") >= 0.3 * med).select("date").sort("date")
    return s.with_row_index("idx"), False


def _unknown_companies(tables: dict[str, pl.DataFrame]) -> list[Finding]:
    if "companies" not in tables:
        return []
    known = set(tables["companies"]["company_id"].to_list())
    out = []
    for name in (
        "index_membership",
        "prices_daily",
        "fundamentals_reported",
        "shares_outstanding",
        "price_adjustment_events",
    ):
        if name not in tables:
            continue
        ids = sorted(set(tables[name]["company_id"].to_list()) - known)
        if ids:
            out.append(
                _f(
                    "COHERENCE_UNKNOWN_COMPANY",
                    ERROR,
                    name,
                    "company_id que no existe en `companies`",
                    ids,
                    "Añade la empresa a `companies` o corrige el identificador.",
                    len(ids),
                )
            )
    return out


# Conceptos que banca y seguros no informan con sentido comparable (ADR 0025).
FINANCIAL_NA_CONCEPTS = (
    "revenue",
    "cash",
    "financial_debt",
    "operating_cash_flow",
    "depreciation_amortization",
)


def _financial_flag(tables: dict[str, pl.DataFrame]) -> list[Finding]:
    """``companies.is_financial``: obligatoria con fundamentales y coherente con los n/a."""
    if "companies" not in tables or "fundamentals_reported" not in tables:
        return []
    comp, fund = tables["companies"], tables["fundamentals_reported"]
    with_fund = set(fund["company_id"].unique().to_list())
    flag = comp.select("company_id", "is_financial")
    missing = sorted(
        flag.filter(pl.col("company_id").is_in(with_fund) & pl.col("is_financial").is_null())[
            "company_id"
        ].to_list()
    )
    out: list[Finding] = []
    if missing:
        out.append(
            _f(
                "FINANCIAL_FLAG_MISSING",
                ERROR,
                "companies",
                "empresas con fundamentales y sin `is_financial`",
                missing,
                "Pon true (banca, seguros) o false en `companies.is_financial`; las cifras "
                "de banca y seguros no son comparables con las del resto (ADR 0025).",
                len(missing),
            )
        )
    na = (
        fund.filter(
            (pl.col("version") == 0)
            & (pl.col("value_status") == "not_applicable")
            & pl.col("concept").is_in(FINANCIAL_NA_CONCEPTS)
        )["company_id"]
        .unique()
        .to_list()
    )
    non_fin = flag.filter(~pl.col("is_financial").fill_null(True))["company_id"].to_list()
    odd = sorted(set(na) & set(non_fin))
    if odd:
        out.append(
            _f(
                "FINANCIAL_FLAG_INCOHERENT",
                WARNING,
                "companies",
                "empresas no financieras con cifras `not_applicable` (propias de banca o seguros)",
                odd,
                "Revisa `is_financial` o `value_status` de esas empresas.",
                len(odd),
            )
        )
    return out


def check_coherence(
    tables: dict[str, pl.DataFrame], manifest: dict[str, Any], thresholds: dict[str, Any]
) -> tuple[list[Finding], dict[str, Any]]:
    out: list[Finding] = _unknown_companies(tables) + _financial_flag(tables)
    metrics: dict[str, Any] = {}
    px = tables["prices_daily"]
    mem = tables["index_membership"]
    as_of = dt.date.fromisoformat(str(manifest["as_of"]))
    sessions, from_calendar = sessions_of(tables)
    metrics["calendar_provided"] = from_calendar
    if not from_calendar:
        out.append(
            Finding(
                "L3",
                "CALENDAR_DERIVED",
                INFO,
                "calendar",
                "sin tabla `calendar`: las sesiones se deducen de los precios",
                fix="Aporta `calendar` para detectar huecos de mercado enteros.",
            )
        )
    n_sessions = sessions.height
    metrics["n_sessions"] = n_sessions
    # --- barras fuera de sesión
    px_idx = px.join(sessions, on="date", how="left")
    off = px_idx.filter(pl.col("idx").is_null())
    if from_calendar and off.height:
        out.append(
            _f(
                "PRICES_OFF_SESSION",
                WARNING,
                "prices_daily",
                "barras en fechas que el calendario marca sin sesión",
                [f"{r['company_id']} {r['date']}" for r in off.head(5).iter_rows(named=True)],
                "Revisa el calendario o elimina esas barras.",
                off.height,
            )
        )
    # --- sesiones sin ninguna barra (solo con calendario aportado)
    if from_calendar:
        priced = set(px["date"].unique().to_list())
        first_px = px["date"].min()
        missing_days = [
            d for d in sessions["date"].to_list() if first_px <= d <= as_of and d not in priced
        ]
        if missing_days:
            out.append(
                _f(
                    "CALENDAR_SESSION_WITHOUT_PRICES",
                    WARNING,
                    "prices_daily",
                    "sesiones del calendario sin ninguna barra de ninguna empresa",
                    missing_days,
                    "Faltan días enteros en la descarga.",
                    len(missing_days),
                )
            )
    # --- huecos por empresa dentro de su rango
    on = (
        px_idx.filter(pl.col("idx").is_not_null())
        .select("company_id", "idx")
        .sort("company_id", "idx")
    )
    g = (
        on.group_by("company_id")
        .agg(
            pl.col("idx").first().alias("first"),
            pl.col("idx").last().alias("last"),
            pl.len().alias("n"),
            (pl.col("idx").diff().fill_null(1) - 1).max().alias("max_gap"),
        )
        .with_columns(
            (
                (pl.col("last") - pl.col("first") + 1 - pl.col("n"))
                / (pl.col("last") - pl.col("first") + 1)
            ).alias("missing_share")
        )
    )
    max_gap = int(thresholds["max_consecutive_missing_sessions"])
    big = g.filter(pl.col("max_gap") > max_gap).sort("max_gap", descending=True)
    if big.height:
        out.append(
            _f(
                "PRICES_GAPS",
                WARNING,
                "prices_daily",
                f"empresas con huecos de más de {max_gap} sesiones seguidas dentro de su rango",
                [
                    f"{r['company_id']}: {r['max_gap']} sesiones"
                    for r in big.head(5).iter_rows(named=True)
                ],
                "Completa los precios o confirma que la empresa estuvo suspendida.",
                big.height,
            )
        )
    metrics["max_gap_by_company"] = dict(
        zip(g["company_id"].to_list(), g["max_gap"].to_list(), strict=True)
    )
    # --- precios fuera de la vida de la cotización
    if "companies" in tables:
        life = tables["companies"].select("company_id", "listing_date", "delisting_date")
        j = px.join(life, on="company_id", how="inner")
        bad = j.filter(
            (pl.col("delisting_date").is_not_null() & (pl.col("date") > pl.col("delisting_date")))
            | (pl.col("listing_date").is_not_null() & (pl.col("date") < pl.col("listing_date")))
        )
        if bad.height:
            out.append(
                _f(
                    "PRICES_OUTSIDE_LISTING",
                    WARNING,
                    "prices_daily",
                    "barras fuera del periodo de cotización de `companies`",
                    [f"{r['company_id']} {r['date']}" for r in bad.head(5).iter_rows(named=True)],
                    "Corrige las fechas de alta o baja o elimina las barras.",
                    bad.height,
                )
            )
    # --- membresía frente a precios
    members = mem.select("company_id", "valid_from", "valid_to").with_columns(
        pl.col("valid_to").fill_null(as_of)
    )
    member_ids = set(members["company_id"].to_list())
    priced_ids = set(px["company_id"].unique().to_list())
    no_px = sorted(member_ids - priced_ids)
    exited = set(mem.filter(pl.col("valid_to").is_not_null())["company_id"].to_list()) - set(
        mem.filter(pl.col("valid_to").is_null())["company_id"].to_list()
    )
    metrics["n_members"] = len(member_ids)
    metrics["n_members_with_prices"] = len(member_ids & priced_ids)
    metrics["n_exited"] = len(exited)
    # bajas con al menos ``min_exited_price_years`` años de precios
    yrs = float(thresholds["min_exited_price_years"])
    span = px.group_by("company_id").agg(
        ((pl.col("date").max() - pl.col("date").min()).dt.total_days() / 365.25).alias("years")
    )
    long_enough = set(span.filter(pl.col("years") >= yrs)["company_id"].to_list())
    metrics["n_exited_with_prices"] = len(exited & long_enough)
    if no_px:
        out.append(
            _f(
                "MEMBERS_WITHOUT_PRICES",
                WARNING,
                "index_membership",
                "empresas de la membresía sin ningún precio",
                no_px,
                "Aporta sus precios; sin ellos baja la cobertura y crece el sesgo.",
                len(no_px),
            )
        )
    missing_exits = sorted(exited - long_enough)
    if missing_exits:
        out.append(
            _f(
                "EXITED_WITHOUT_PRICES",
                WARNING,
                "index_membership",
                f"bajas sin al menos {yrs:g} año(s) de precios",
                missing_exits,
                "Las bajas del índice son las que evitan el sesgo de supervivencia.",
                len(missing_exits),
            )
        )
    # cobertura por fecha: miembros activos y miembros con precio
    s = sessions.filter(pl.col("date") >= px["date"].min()).filter(pl.col("date") <= as_of)
    if s.height and members.height:
        act = s.join(members, how="cross").filter(
            (pl.col("date") >= pl.col("valid_from")) & (pl.col("date") <= pl.col("valid_to"))
        )
        per_date = act.group_by("date").agg(pl.len().alias("active"))
        priced_member = act.join(
            px.select("company_id", "date").with_columns(pl.lit(True).alias("has_px")),
            on=["company_id", "date"],
            how="left",
        )
        pm = priced_member.group_by("date").agg(
            pl.col("has_px").fill_null(False).sum().alias("with_px"), pl.len().alias("active")
        )
        metrics["share_dates_with_membership"] = per_date.height / s.height
        agg = pm.select(
            pl.col("active").sum().alias("tot"),
            pl.col("with_px").sum().alias("hit"),
            pl.col("with_px").median().alias("med"),
            pl.col("with_px").min().alias("lo"),
        ).row(0, named=True)
        metrics["share_member_dates_with_prices"] = (
            float(agg["hit"]) / float(agg["tot"]) if agg["tot"] else 0.0
        )
        metrics["median_eligible_per_date"] = float(agg["med"] or 0.0)
        metrics["min_eligible_per_date"] = int(agg["lo"] or 0)
        metrics["first_price_date"] = px["date"].min()
        metrics["first_membership_date"] = mem["valid_from"].min()
    else:
        metrics.update(
            share_dates_with_membership=0.0,
            share_member_dates_with_prices=0.0,
            median_eligible_per_date=0.0,
            min_eligible_per_date=0,
        )
    # --- fundamentales, acciones, eventos
    if "fundamentals_reported" in tables:
        extra = sorted(set(tables["fundamentals_reported"]["company_id"].to_list()) - member_ids)
        if extra:
            out.append(
                _f(
                    "FUNDAMENTALS_NOT_MEMBERS",
                    INFO,
                    "fundamentals_reported",
                    "fundamentales de empresas que nunca fueron miembros (no se usarán)",
                    extra,
                    count=len(extra),
                )
            )
        cur = tables["fundamentals_reported"].filter(pl.col("currency") != manifest["currency"])
        if cur.height:
            out.append(
                _f(
                    "FUNDAMENTALS_OTHER_CURRENCY",
                    WARNING,
                    "fundamentals_reported",
                    f"cifras en una divisa distinta de la del mercado ({manifest['currency']})",
                    sorted(set(cur["currency"].to_list())),
                    "Convierte o declara la divisa.",
                    cur.height,
                )
            )
    if "price_adjustment_events" in tables:
        ev = tables["price_adjustment_events"].join(
            px.group_by("company_id").agg(
                pl.col("date").min().alias("lo"), pl.col("date").max().alias("hi")
            ),
            on="company_id",
            how="left",
        )
        out_of_range = ev.filter(
            pl.col("lo").is_null()
            | (pl.col("date") < pl.col("lo"))
            | (pl.col("date") > pl.col("hi"))
        )
        if out_of_range.height:
            out.append(
                _f(
                    "EVENTS_OUTSIDE_PRICE_RANGE",
                    WARNING,
                    "price_adjustment_events",
                    "eventos fuera del rango de precios de la empresa",
                    [
                        f"{r['company_id']} {r['date']}"
                        for r in out_of_range.head(5).iter_rows(named=True)
                    ],
                    count=out_of_range.height,
                )
            )
    return out, metrics
