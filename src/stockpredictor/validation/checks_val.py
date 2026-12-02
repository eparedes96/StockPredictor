"""Controles del perfil P-VAL (ADR 0065): acciones, cierre real y puntos de capitalización.

Cada control declara qué detecta y qué no: el validador dice si el paquete es consistente, no si es
verdadero. Los umbrales están en ``configs/input_profiles.yaml`` (``proposed_signed``).

* ``VAL_SHARES_UNDECLARED_SPLIT`` (error): el recuento salta como un split simple sin split
  declarado entre sus fechas de referencia.
* ``VAL_SHARES_JUMP`` (aviso): salto grande sin split (ampliación, reducción, fusión); revisar con
  el hecho relevante.
* ``VAL_SHARES_SPLIT_MISMATCH`` (error): hay un split declarado y el recuento no lo refleja.
* ``VAL_CAPITAL_NOMINAL_MISMATCH`` (error): ``shares`` distinto de ``capital / nominal``.
* ``VAL_CLOSE_RAW_STEP_NO_EVENT`` (aviso): el cociente ``close_raw / close_split_adjusted`` cambia
  sin un split que lo explique; el calendario de splits está incompleto o el cierre es dudoso.
* ``VAL_MCAP_VS_PUBLISHED`` y ``VAL_SHARES_VS_PUBLISHED``: ``close_raw × acciones`` o las acciones
  frente a un punto contrastado con una fuente independiente (aviso o error por tolerancia).
"""

from __future__ import annotations

import math
from typing import Any

import polars as pl

from stockpredictor.transform import valuation as tv
from stockpredictor.validation.checks_l3 import sessions_of
from stockpredictor.validation.findings import ERROR, WARNING, Finding, examples_from

SIMPLE_FACTORS = (2, 3, 4, 5, 6, 8, 10, 20, 25, 50, 100)
SIMPLE_TOL = 0.03


def _f(
    level: str,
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
        level,
        code,
        sev,
        table,
        msg,
        count=count if count is not None else max(len(vals), 1),
        examples=examples_from(vals),
        fix=fix,
    )


def is_simple_ratio(x: float) -> bool:
    """``x`` o ``1/x`` es (casi) un entero típico de split: 2, 3, 4, 5, 10…"""
    if not x or x <= 0 or not math.isfinite(x):
        return False
    return any(abs(x / k - 1) <= SIMPLE_TOL or abs(x * k - 1) <= SIMPLE_TOL for k in SIMPLE_FACTORS)


def _chain(sh: pl.DataFrame, events: pl.DataFrame | None) -> pl.DataFrame:
    """Pares de cifras consecutivas por empresa con el factor de split entre sus referencias."""
    s = sh.select(
        "company_id",
        "available_at",
        "shares",
        pl.coalesce(pl.col("as_of_date"), pl.col("available_at")).alias("ref"),
    ).sort("company_id", "available_at")
    s = s.with_columns(
        pl.col("shares").shift(1).over("company_id").alias("prev_shares"),
        pl.col("ref").shift(1).over("company_id").alias("prev_ref"),
        pl.col("available_at").shift(1).over("company_id").alias("prev_available_at"),
    ).filter(pl.col("prev_shares").is_not_null())
    sp = tv.splits_table(events)
    if sp.height and s.height:
        fac = (
            s.with_row_index("_i")
            .join(sp, on="company_id", how="inner")
            .filter((pl.col("ex_date") > pl.col("prev_ref")) & (pl.col("ex_date") <= pl.col("ref")))
            .group_by("_i")
            .agg(pl.col("ratio").product().alias("factor"))
        )
        s = s.with_row_index("_i").join(fac, on="_i", how="left").drop("_i")
    else:
        s = s.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor"))
    return s.with_columns(
        pl.col("factor").fill_null(1.0),
        (pl.col("shares") / (pl.col("prev_shares") * pl.col("factor").fill_null(1.0))).alias(
            "resid"
        ),
    )


def check_shares_chain(
    sh: pl.DataFrame, events: pl.DataFrame | None, th: dict[str, Any]
) -> list[Finding]:
    out: list[Finding] = []
    ch = _chain(sh, events)
    if ch.height == 0:
        return out
    jump = float(th["shares_jump_threshold"])
    stol = float(th["shares_split_rel_tol"])
    rows = list(ch.iter_rows(named=True))
    mismatch = [r for r in rows if r["factor"] != 1.0 and abs(r["resid"] - 1) > stol]
    free = [r for r in rows if r["factor"] == 1.0 and abs(r["resid"] - 1) > jump]
    undeclared = [r for r in free if is_simple_ratio(r["resid"])]
    other = [r for r in free if not is_simple_ratio(r["resid"])]
    if mismatch:
        out.append(
            _f(
                "L4",
                "VAL_SHARES_SPLIT_MISMATCH",
                ERROR,
                "shares_outstanding",
                "un split declarado no se refleja en el recuento de acciones",
                [
                    f"{r['company_id']} {r['prev_ref']}→{r['ref']}: {r['prev_shares']:.0f}→"
                    f"{r['shares']:.0f} (split ×{r['factor']:g})"
                    for r in mismatch
                ],
                "Las acciones se expresan en la base de splits de `as_of_date`: tras un split "
                "multiplícalas por su factor o corrige el calendario de eventos.",
                len(mismatch),
            )
        )
    if undeclared:
        out.append(
            _f(
                "L4",
                "VAL_SHARES_UNDECLARED_SPLIT",
                ERROR,
                "shares_outstanding",
                "el recuento cambia como un split simple sin split declarado",
                [
                    f"{r['company_id']} {r['prev_ref']}→{r['ref']}: ×{r['resid']:.4g}"
                    for r in undeclared
                ],
                "Declara el split en `price_adjustment_events` o corrige el nominal o el capital.",
                len(undeclared),
            )
        )
    if other:
        out.append(
            _f(
                "L4",
                "VAL_SHARES_JUMP",
                WARNING,
                "shares_outstanding",
                f"el recuento cambia más de {jump:.0%} sin split (¿ampliación, reducción, fusión?)",
                [f"{r['company_id']} {r['prev_ref']}→{r['ref']}: ×{r['resid']:.4g}" for r in other],
                "Contrasta con el hecho relevante; si es correcto, deja el aviso.",
                len(other),
            )
        )
    return out


def check_capital_nominal(sh: pl.DataFrame, th: dict[str, Any]) -> list[Finding]:
    tol = float(th["shares_capital_nominal_rel_tol"])
    if "shares_source" not in sh.columns:
        return []
    c = sh.filter(
        (pl.col("shares_source") == "capital_over_nominal")
        & pl.col("capital_value").is_not_null()
        & pl.col("nominal_value").is_not_null()
    ).with_columns((pl.col("capital_value") / pl.col("nominal_value")).alias("calc"))
    bad = c.filter(((pl.col("shares") - pl.col("calc")).abs() / pl.col("shares")) > tol)
    if bad.height == 0:
        return []
    return [
        _f(
            "L3",
            "VAL_CAPITAL_NOMINAL_MISMATCH",
            ERROR,
            "shares_outstanding",
            "shares distinto de capital_value / nominal_value",
            [
                f"{r['company_id']} {r['available_at']}: {r['shares']:.0f} vs {r['calc']:.0f}"
                for r in bad.iter_rows(named=True)
            ],
            "Revisa unidades del capital (euros, no miles) y el nominal vigente en esa fecha.",
            bad.height,
        )
    ]


def check_close_raw_steps(
    px: pl.DataFrame, events: pl.DataFrame | None, th: dict[str, Any]
) -> tuple[list[Finding], dict[str, Any]]:
    """El cociente ``close_raw / close_split_adjusted`` solo cambia en un split (en −ln ratio)."""
    tol = float(th["adj_ratio_step_tol"])
    both = px.filter(
        pl.col("close_raw").is_not_null() & pl.col("close_split_adjusted").is_not_null()
    )
    if both.height == 0:
        return [], {"close_raw_steps_checked": 0, "close_raw_steps_unexplained": 0}
    s = (
        both.sort("company_id", "date")
        .with_columns((pl.col("close_raw") / pl.col("close_split_adjusted")).log().alias("lr"))
        .with_columns(
            (pl.col("lr") - pl.col("lr").shift(1).over("company_id")).alias("step"),
            pl.col("date").shift(1).over("company_id").alias("prev_date"),
        )
        .filter(pl.col("step").is_not_null() & (pl.col("step").abs() > tol))
    )
    sp = tv.splits_table(events)
    if s.height and sp.height:
        exp = (
            s.with_row_index("_i")
            .join(sp, on="company_id", how="inner")
            .filter(
                (pl.col("ex_date") > pl.col("prev_date")) & (pl.col("ex_date") <= pl.col("date"))
            )
            .group_by("_i")
            .agg((-pl.col("ratio").log().sum()).alias("expected"))
        )
        s = s.with_row_index("_i").join(exp, on="_i", how="left").drop("_i")
    else:
        s = s.with_columns(pl.lit(None, dtype=pl.Float64).alias("expected"))
    bad = s.filter(
        pl.col("expected").is_null() | ((pl.col("step") - pl.col("expected")).abs() > tol)
    )
    metrics = {
        "close_raw_steps_checked": both.height,
        "close_raw_steps_unexplained": bad.height,
    }
    if bad.height == 0:
        return [], metrics
    return [
        _f(
            "L3",
            "VAL_CLOSE_RAW_STEP_NO_EVENT",
            WARNING,
            "prices_daily",
            "close_raw / close_split_adjusted cambia sin un split que lo explique",
            [
                f"{r['company_id']} {r['prev_date']}→{r['date']}: paso {r['step']:+.3f}"
                for r in bad.iter_rows(named=True)
            ],
            "Falta un split en `price_adjustment_events` o un cierre es erróneo; el tramo anterior "
            "queda sin verificar.",
            bad.height,
        )
    ], metrics


def check_points(
    vp: pl.DataFrame,
    px: pl.DataFrame,
    sh: pl.DataFrame,
    events: pl.DataFrame | None,
    tables: dict[str, pl.DataFrame],
    th: dict[str, Any],
) -> tuple[list[Finding], dict[str, Any]]:
    """Puntos ``shares`` y ``market_cap`` frente al recuento y al cierre del paquete."""
    pts = vp.filter(pl.col("kind").is_in(["shares", "market_cap"]))
    metrics: dict[str, Any] = {"n_verified_shares": 0, "n_verified_market_cap": 0}
    if pts.height == 0:
        return [], metrics
    warn, err = float(th["mcap_published_warn_rel"]), float(th["mcap_published_error_rel"])
    sessions = sessions_of(tables)[0]["date"].to_list()
    # la ventana de dividendos no interviene en la alineación de acciones
    params = tv.ValuationParams(int(th["max_shares_staleness_days"]), 1, allow_test_data=True)
    keys = pts.select("company_id", "date").unique()
    al = tv.align_shares(sh, keys, sessions, events, params)
    j = (
        pts.join(
            al.select("company_id", "date", "shares_asof"), on=["company_id", "date"], how="left"
        )
        .join(px.select("company_id", "date", "close_raw"), on=["company_id", "date"], how="left")
        .with_columns(
            pl.when(pl.col("kind") == "shares")
            .then(pl.col("shares_asof"))
            .otherwise(pl.col("shares_asof") * pl.col("close_raw"))
            .alias("calc")
        )
    )
    unc = j.filter(pl.col("calc").is_null())
    cmp = j.filter(pl.col("calc").is_not_null()).with_columns(
        ((pl.col("calc") - pl.col("value")).abs() / pl.col("value")).alias("rel")
    )
    out: list[Finding] = []
    if unc.height:
        out.append(
            _f(
                "L4",
                "VERIFY_POINT_NOT_COMPARABLE",
                WARNING,
                "verification_points",
                "puntos de acciones o capitalización sin recuento vigente o sin close_raw",
                [f"{r['kind']} {r['company_id']} {r['date']}" for r in unc.iter_rows(named=True)],
                count=unc.height,
            )
        )
    for kind, code in (
        ("market_cap", "VAL_MCAP_VS_PUBLISHED"),
        ("shares", "VAL_SHARES_VS_PUBLISHED"),
    ):
        k = cmp.filter(pl.col("kind") == kind)
        metrics[f"n_verified_{kind}"] = k.filter(pl.col("rel") <= warn).height
        for sev, lo, hi, label in (
            (ERROR, err, None, "supera la tolerancia de error"),
            (WARNING, warn, err, "supera la tolerancia de aviso"),
        ):
            sel = k.filter(pl.col("rel") > lo)
            if hi is not None:
                sel = sel.filter(pl.col("rel") <= hi)
            if sel.height:
                out.append(
                    _f(
                        "L4",
                        code,
                        sev,
                        "verification_points",
                        f"{kind}: la diferencia con la fuente independiente {label} ({lo:.0%})",
                        [
                            f"{r['company_id']} {r['date']}: {r['calc']:.6g} vs {r['value']:.6g}"
                            for r in sel.iter_rows(named=True)
                        ],
                        "Revisa recuento, cierre real o la propia fuente de contraste.",
                        sel.height,
                    )
                )
    return out, metrics


def check_valuation(
    tables: dict[str, pl.DataFrame], manifest: dict[str, Any], th: dict[str, Any]
) -> tuple[list[Finding], dict[str, Any]]:
    """Controles de P-VAL sobre las tablas ya válidas en esquema e integridad."""
    out: list[Finding] = []
    metrics: dict[str, Any] = {}
    px = tables["prices_daily"]
    events = tables.get("price_adjustment_events")
    f, m = check_close_raw_steps(px, events, th)
    out += f
    metrics.update(m)
    sh = tables.get("shares_outstanding")
    if sh is None or sh.height == 0:
        return out, metrics
    out += check_shares_chain(sh, events, th)
    out += check_capital_nominal(sh, th)
    if "verification_points" in tables:
        f, m = check_points(tables["verification_points"], px, sh, events, tables, th)
        out += f
        metrics.update(m)
    metrics["shares_rows"] = sh.height
    est = sh.select(pl.col("available_at_estimated").fill_null(False).cast(pl.Float64).mean())
    metrics["shares_available_at_estimated_share"] = float(est.item() or 0.0)
    return out, metrics
