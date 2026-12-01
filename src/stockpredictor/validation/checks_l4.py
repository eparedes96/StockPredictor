"""L4: point-in-time, saltos de precio, puntos de verificación y sonda de fuga del propio código.

El validador no puede demostrar que una fecha declarada real lo sea: detecta lo que delata un
defecto (retraso constante, procedencia contradictoria, reexpresiones ausentes, saltos sin evento).
"""

from __future__ import annotations

import random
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
        "L4",
        code,
        sev,
        table,
        msg,
        count=count if count is not None else max(len(vals), 1),
        examples=examples_from(vals),
        fix=fix,
    )


def _pct(s: pl.Series, q: float) -> float:
    v = s.quantile(q, "linear")
    return float(v) if isinstance(v, int | float) else 0.0


def check_fundamentals_pit(
    fund: pl.DataFrame, manifest: dict[str, Any], th: dict[str, Any]
) -> tuple[list[Finding], dict[str, Any]]:
    out: list[Finding] = []
    m: dict[str, Any] = {}
    prov = manifest.get("provenance", {})
    first = fund.filter(pl.col("version") == 0).unique(["company_id", "scope", "period_end"])
    est_mean = fund.select(pl.col("available_at_estimated").cast(pl.Float64).mean()).item()
    est_share = float(est_mean or 0.0)
    real = first.filter(~pl.col("available_at_estimated"))
    m["share_available_at_estimated"] = est_share
    m["n_real_filings"] = real.height
    if real.height:
        d = (real["available_at"] - real["period_end"]).dt.total_days()
        m.update(delay_p5=_pct(d, 0.05), delay_median=_pct(d, 0.5), delay_p95=_pct(d, 0.95))
        if real.height >= int(th["constant_delay_min_filings"]) and d.n_unique() == 1:
            out.append(
                _f(
                    "PIT_CONSTANT_DELAY",
                    WARNING,
                    "fundamentals_reported",
                    f"todos los informes 'reales' tienen el mismo retraso ({int(d[0])} días): "
                    "parece una fecha estimada declarada como real",
                    [int(d[0])],
                    "Marca `available_at_estimated = true` o aporta las fechas reales.",
                )
            )
        if m["delay_p95"] > float(th["max_delay_p95_days"]):
            out.append(
                _f(
                    "PIT_DELAY_TOO_LONG",
                    WARNING,
                    "fundamentals_reported",
                    f"p95 del retraso = {m['delay_p95']:.0f} días (> {th['max_delay_p95_days']})",
                    fix="Revisa si `available_at` es la fecha de publicación o la de otro hecho.",
                )
            )
        # misma fecha para muchos periodos de una empresa = fecha de descarga
        dup = real.group_by(["company_id", "available_at"]).agg(
            pl.col("period_end").n_unique().alias("n")
        )
        dup = dup.filter(pl.col("n") >= 3)
        if dup.height:
            out.append(
                _f(
                    "PIT_SAME_DATE_MANY_PERIODS",
                    WARNING,
                    "fundamentals_reported",
                    "una empresa con la misma fecha de publicación para 3 o más periodos",
                    [
                        f"{r['company_id']} {r['available_at']}"
                        for r in dup.head(5).iter_rows(named=True)
                    ],
                    "Suele ser la fecha de descarga, no la de publicación.",
                    dup.height,
                )
            )
    m["has_pit_versions"] = bool((fund["version"] > 0).any())
    m["has_first_release_value"] = bool(
        fund.filter(pl.col("version") > 0)["first_release_value"].is_not_null().any()
    )
    if not m["has_pit_versions"]:
        out.append(
            _f(
                "PIT_NO_VERSIONS",
                WARNING,
                "fundamentals_reported",
                "ninguna reexpresión: solo hay una versión por cifra",
                fix="Si el proveedor solo da la última cifra, el resultado lleva la etiqueta "
                "'sin versiones point-in-time' y se anota en docs/limitaciones.md (regla 2).",
            )
        )
    origin = str(prov.get("available_at_origin", ""))
    if origin == "source" and est_share > 0:
        out.append(
            _f(
                "PROVENANCE_CONTRADICTION",
                ERROR,
                "fundamentals_reported",
                f"available_at_origin=source pero {est_share:.0%} de las cifras están estimadas",
                fix="Declara `mixed` o `estimated` en el manifiesto, o aporta las fechas reales.",
            )
        )
    if origin == "estimated" and est_share < 1.0:
        out.append(
            _f(
                "PROVENANCE_CONTRADICTION",
                WARNING,
                "fundamentals_reported",
                "se declara available_at_origin=estimated pero hay cifras con fecha real",
            )
        )
    if est_share > 0:
        out.append(
            _f(
                "DATES_ESTIMATED_LABEL",
                INFO,
                "fundamentals_reported",
                f"{est_share:.0%} de las cifras con available_at estimado (etiqueta obligatoria)",
            )
        )
    return out, m


def check_price_jumps(
    px: pl.DataFrame, events: pl.DataFrame | None, th: dict[str, Any]
) -> tuple[list[Finding], dict[str, Any]]:
    out: list[Finding] = []
    m: dict[str, Any] = {}
    p = (
        px.sort("company_id", "date")
        .with_columns(
            (
                pl.col("close_split_adjusted")
                / pl.col("close_split_adjusted").shift(1).over("company_id")
            )
            .log()
            .alias("ret"),
            (pl.col("adj_close") / pl.col("close_split_adjusted")).log().alias("lr"),
        )
        .with_columns((pl.col("lr") - pl.col("lr").shift(1).over("company_id")).alias("dlr"))
    )
    ev_dates = events.select("company_id", "date", "event_kind") if events is not None else None
    jump = p.filter(pl.col("ret").abs() > float(th["jump_abs_log_return"]))
    if ev_dates is not None and jump.height:
        splits = (
            ev_dates.filter(pl.col("event_kind") == "split")
            .select("company_id", "date")
            .with_columns(pl.lit(True).alias("has_split"))
        )
        jump = jump.join(splits, on=["company_id", "date"], how="left").filter(
            pl.col("has_split").is_null()
        )
    m["n_unexplained_jumps"] = jump.height
    if jump.height:
        out.append(
            _f(
                "PRICE_JUMP_UNEXPLAINED",
                WARNING,
                "prices_daily",
                f"retornos diarios con |ln| > {th['jump_abs_log_return']} sin split declarado",
                [
                    f"{r['company_id']} {r['date']} ln={r['ret']:.2f}"
                    for r in jump.head(5).iter_rows(named=True)
                ],
                "Declara el split en `price_adjustment_events` o corrige el precio.",
                jump.height,
            )
        )
    if events is None:
        out.append(
            _f(
                "PRICE_NO_EVENTS_TABLE",
                INFO,
                "price_adjustment_events",
                "sin eventos: no se pueden explicar escalones de adj_close ni saltos por split",
                fix="Aporta `price_adjustment_events` con splits y dividendos.",
            )
        )
    else:
        step = p.filter(pl.col("dlr").abs() > float(th["adj_ratio_step_tol"]))
        step = step.join(
            events.select("company_id", "date").unique().with_columns(pl.lit(True).alias("ev")),
            on=["company_id", "date"],
            how="left",
        ).filter(pl.col("ev").is_null())
        m["n_ratio_steps_without_event"] = step.height
        if step.height:
            out.append(
                _f(
                    "PRICE_RATIO_STEP_NO_EVENT",
                    WARNING,
                    "prices_daily",
                    "escalones de adj_close/close sin dividendo ni split declarado",
                    [f"{r['company_id']} {r['date']}" for r in step.head(5).iter_rows(named=True)],
                    "Declara el evento o revisa el ajuste del proveedor.",
                    step.height,
                )
            )
    run = int(th["flat_run_sessions"])
    flat = (
        px.sort("company_id", "date")
        .with_columns(
            (
                pl.col("adj_close").fill_null(pl.col("close_split_adjusted"))
                != pl.col("adj_close")
                .fill_null(pl.col("close_split_adjusted"))
                .shift(1)
                .over("company_id")
            )
            .fill_null(True)
            .alias("chg")
        )
        .with_columns(pl.col("chg").cum_sum().over("company_id").alias("blk"))
        .group_by("company_id", "blk")
        .agg(pl.len().alias("n"), pl.col("date").first().alias("d0"))
        .filter(pl.col("n") >= run)
    )
    if flat.height:
        out.append(
            _f(
                "PRICE_FLAT_RUN",
                WARNING,
                "prices_daily",
                f"{run} o más barras seguidas con el mismo precio (suspensión o relleno)",
                [
                    f"{r['company_id']} desde {r['d0']} ({r['n']})"
                    for r in flat.head(5).iter_rows(named=True)
                ],
                count=flat.height,
            )
        )
    return out, m


def check_verification(
    vp: pl.DataFrame,
    px: pl.DataFrame,
    fund: pl.DataFrame | None,
    th: dict[str, Any],
    price_provider: str | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """Puntos ``close_raw`` y ``available_at`` (los de acciones y capitalización, en checks_val).

    Un punto de ``close_raw`` es **acierto** si su diferencia relativa es ≤
    ``verification_close_rel_tol``; entre esa tolerancia y ``verification_close_error_rel`` es
    fallo (aviso); por encima es error.
    Un punto cuya fuente es el propio proveedor de precios del paquete no es independiente y no
    cuenta en la muestra."""
    out: list[Finding] = []
    tol = float(th["verification_close_rel_tol"])
    err = float(th["verification_close_error_rel"])
    cl = vp.filter(pl.col("kind") == "close_raw")
    if price_provider:
        own = price_provider.strip().lower()
        same = cl.filter(
            (pl.col("source").str.to_lowercase() == own)
            | (pl.col("source_independent_of").fill_null("").str.to_lowercase() == own)
        )
        if same.height:
            out.append(
                _f(
                    "VERIFY_NOT_INDEPENDENT",
                    WARNING,
                    "verification_points",
                    "puntos cuya fuente es el proveedor de precios del paquete: no cuentan",
                    [f"{r['company_id']} {r['date']}" for r in same.iter_rows(named=True)],
                    "Contrasta con una fuente distinta de la que dio el cierre.",
                    same.height,
                )
            )
            cl = cl.join(same.select("company_id", "date"), on=["company_id", "date"], how="anti")
    cl = cl.join(
        px.select("company_id", "date", "close_raw"), on=["company_id", "date"], how="left"
    )
    miss = cl.filter(pl.col("close_raw").is_null())
    cmp = cl.filter(pl.col("close_raw").is_not_null()).with_columns(
        ((pl.col("close_raw") - pl.col("value")).abs() / pl.col("value")).alias("rel")
    )
    bad = cmp.filter(pl.col("rel") > err)
    soft = cmp.filter((pl.col("rel") > tol) & (pl.col("rel") <= err))
    good = cmp.filter(pl.col("rel") <= tol).height
    if miss.height:
        out.append(
            _f(
                "VERIFY_CLOSE_NOT_IN_PRICES",
                WARNING,
                "verification_points",
                "puntos de verificación sin `close_raw` en prices_daily",
                [f"{r['company_id']} {r['date']}" for r in miss.head(5).iter_rows(named=True)],
                count=miss.height,
            )
        )
    if soft.height:
        out.append(
            _f(
                "VERIFY_CLOSE_MISS",
                WARNING,
                "verification_points",
                f"close_raw se aparta más de {tol:.1%} del cierre contrastado",
                [
                    f"{r['company_id']} {r['date']}: {r['close_raw']} vs {r['value']}"
                    for r in soft.iter_rows(named=True)
                ],
                "Cuenta como fallo en la tasa de aciertos.",
                soft.height,
            )
        )
    if bad.height:
        out.append(
            _f(
                "VERIFY_CLOSE_MISMATCH",
                ERROR,
                "verification_points",
                f"close_raw distinto en más de {err:.0%} del cierre contrastado",
                [
                    f"{r['company_id']} {r['date']}: {r['close_raw']} vs {r['value']}"
                    for r in bad.head(5).iter_rows(named=True)
                ],
                "El cierre real del paquete no es fiable: revísalo antes de activar valoraciones.",
                bad.height,
            )
        )
    n_av_ok = 0
    if fund is not None:
        av = vp.filter(pl.col("kind") == "available_at").join(
            fund.filter(pl.col("version") == 0)
            .unique(["company_id", "period_end"])
            .select("company_id", pl.col("period_end").alias("date"), "available_at"),
            on=["company_id", "date"],
            how="left",
        )
        wrong = av.filter(
            pl.col("available_at").is_not_null() & (pl.col("available_at") != pl.col("date_value"))
        )
        n_av_ok = av.filter(pl.col("available_at") == pl.col("date_value")).height
        if wrong.height:
            out.append(
                _f(
                    "VERIFY_AVAILABLE_AT_MISMATCH",
                    ERROR,
                    "verification_points",
                    "available_at del paquete distinto de la fecha contrastada",
                    [
                        f"{r['company_id']} {r['date']}: {r['available_at']} vs {r['date_value']}"
                        for r in wrong.head(5).iter_rows(named=True)
                    ],
                    "Las fechas de publicación del paquete no son fiables.",
                    wrong.height,
                )
            )
    return out, {
        "n_verified_close_raw": good,
        "n_verification_close_compared": cmp.height,
        "n_verification_close_errors": bad.height,
        "n_verified_available_at": n_av_ok,
    }


def leakage_probe(
    px: pl.DataFrame, seed: int = 0, n_cuts: int = 2, max_companies: int = 15
) -> list[Finding]:
    """Sonda del código propio: las técnicas pasadas no cambian si se altera el futuro."""
    from stockpredictor.features import technical
    from stockpredictor.transform.panel import sessions_table

    ids = sorted(px["company_id"].unique().to_list())[:max_companies]
    p = (
        px.filter(pl.col("company_id").is_in(ids))
        .select(
            "company_id",
            "date",
            pl.coalesce("adj_close", "close_split_adjusted").alias("adj_close"),
        )
        .drop_nulls()
    )
    dates = sorted(p["date"].unique().to_list())
    if len(dates) < 400:
        return [
            _f(
                "PROBE_SKIPPED",
                INFO,
                "(sonda)",
                "historia corta (< 400 sesiones): sonda de fuga omitida",
            )
        ]

    def table(df: pl.DataFrame) -> pl.DataFrame:
        return technical.feature_table(df, sessions_table(df)).sort("company_id", "si")

    full = table(p)
    rng = random.Random(seed)
    for cut in sorted(rng.sample(dates[300:-1], k=min(n_cuts, len(dates) - 301))):
        ref = full.filter(pl.col("date") <= cut)
        trunc = table(p.filter(pl.col("date") <= cut))
        bumped = table(
            p.with_columns(
                pl.when(pl.col("date") > cut)
                .then(pl.col("adj_close") * 3.7)
                .otherwise(pl.col("adj_close"))
                .alias("adj_close")
            )
        ).filter(pl.col("date") <= cut)
        for name, other in (("truncado", trunc), ("alterado", bumped)):
            # una empresa que aún no cotiza en el corte no existe en la tabla truncada: no es fuga
            ref_c = ref.filter(pl.col("company_id").is_in(other["company_id"].unique()))
            if ref_c.shape != other.shape or not ref_c.equals(other, null_equal=True):
                try:
                    from polars.testing import assert_frame_equal

                    assert_frame_equal(ref_c, other, check_exact=False, abs_tol=1e-9)
                except AssertionError:
                    return [
                        _f(
                            "PROBE_FEATURE_LEAKAGE",
                            ERROR,
                            "(sonda)",
                            f"las técnicas de fechas ≤ {cut} cambian al dejar el futuro {name}",
                            [str(cut)],
                            "Es un defecto del código de features, no de los datos.",
                        )
                    ]
    return [
        _f("PROBE_OK", INFO, "(sonda)", f"{n_cuts} cortes aleatorios: sin fuga en las técnicas")
    ]


def check_pit(
    tables: dict[str, pl.DataFrame],
    manifest: dict[str, Any],
    th: dict[str, Any],
    run_probe: bool = True,
) -> tuple[list[Finding], dict[str, Any]]:
    out: list[Finding] = []
    metrics: dict[str, Any] = {}
    px = tables["prices_daily"]
    f, m = check_price_jumps(px, tables.get("price_adjustment_events"), th)
    out += f
    metrics.update(m)
    fund = tables.get("fundamentals_reported")
    if fund is not None:
        f, m = check_fundamentals_pit(fund, manifest, th)
        out += f
        metrics.update(m)
    if "verification_points" in tables:
        provider = ((manifest.get("tables") or {}).get("prices_daily") or {}).get("provider")
        f, m = check_verification(
            tables["verification_points"], px, fund, th, str(provider) if provider else None
        )
        out += f
        metrics.update(m)
    else:
        metrics.update(
            n_verified_close_raw=0,
            n_verification_close_compared=0,
            n_verification_close_errors=0,
            n_verified_available_at=0,
        )
    if manifest.get("is_test_data") is False:
        for name, df in tables.items():
            if "is_test_data" in df.columns and bool(df["is_test_data"].any()):
                out.append(
                    _f(
                        "TEST_DATA_IN_REAL_PACKAGE",
                        ERROR,
                        name,
                        "filas marcadas como prueba en un paquete declarado real",
                        fix="Los datos de prueba nunca entran en un paquete real.",
                    )
                )
    elif manifest.get("is_test_data") is True:
        out.append(
            _f(
                "PACKAGE_IS_TEST_DATA",
                INFO,
                "(paquete)",
                "paquete de prueba: no puede dar un veredicto de entrenamiento real",
            )
        )
    if run_probe:
        out += leakage_probe(px)
    return out, metrics
