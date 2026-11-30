"""Informe de cobertura de la alineación de fundamentales (FS-3, ADR 0056).

Mide, sobre miembros del IBEX en fechas de decisión semanales, cuántas filas tienen informe
vigente, cuántas lo pierden por ``max_staleness_days`` (ADR 0051, **no se cambia** al ver el
resultado), qué estado tiene cada TTM y cuánto cambia la cifra al usar la primera publicación.
Con sesgo de supervivencia (solo hay informes de los emisores con identidad y XBRL leído).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl

from stockpredictor.transform import fundamentals as fu
from stockpredictor.transform.panel import (
    build_skeleton,
    decision_dates,
    sessions_table,
)

CHECK = ["revenue_ttm", "net_income_ttm", "operating_cash_flow_ttm", "total_assets_t0"]


def _md(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in df.iter_rows():
        out.append("| " + " | ".join("" if v is None else str(v) for v in r) + " |")
    return "\n".join(out)


def compute(
    reported: pl.DataFrame,
    filings: pl.DataFrame,
    prices: pl.DataFrame,
    intervals: pl.DataFrame,
    financial: set[str],
    params: fu.AlignParams,
    final_test_years: int,
    horizon_days: int,
) -> dict[str, object]:
    sess = sessions_table(prices)
    cal = sess["date"].to_list()
    dec = decision_dates(sess, "weekly")
    sk = build_skeleton(sess, intervals, horizon_days, "weekly").filter(pl.col("in_universe"))
    keys = sk.select("company_id", "date")
    # Solo desde la primera publicación: antes no hay nada que medir.
    first_pub = filings["available_at"].min()
    keys = keys.filter(pl.col("date") >= first_pub)
    al = fu.align_fundamentals(reported, keys, cal, params)
    first = fu.align_fundamentals(
        reported, keys, cal, fu.AlignParams(params.max_staleness_days, "first_release")
    )
    al = al.with_columns(
        pl.col("company_id").is_in(list(financial)).alias("is_financial"),
        pl.col("date").dt.year().alias("year"),
    )
    usable = pl.col("has_report") & ~pl.col("is_stale")
    by_year = (
        al.group_by("year")
        .agg(
            pl.len().alias("rows"),
            (usable.mean() * 100).round(1).alias("pct_fresh_report"),
            (pl.col("is_stale").mean() * 100).round(1).alias("pct_stale"),
            ((~pl.col("has_report")).mean() * 100).round(1).alias("pct_no_report"),
            (pl.col("scope_fallback").mean() * 100).round(1).alias("pct_individual"),
            *[
                ((pl.col(f"{c}_status") == "ok").mean() * 100).round(1).alias(f"pct_{c}_ok")
                for c in ("net_income_ttm", "revenue_ttm", "total_assets_t0")
            ],
            pl.col("days_since_report").median().alias("median_days_since_report"),
        )
        .sort("year")
    )
    status = (
        pl.concat(
            [
                al.group_by(pl.col(f"{c}_status").alias("status"))
                .len()
                .with_columns(pl.lit(c).alias("quantity"))
                for c in ("net_income_ttm", "revenue_ttm", "operating_cash_flow_ttm")
            ]
        )
        .pivot(on="status", index="quantity", values="len")
        .fill_null(0)
    )
    # Diferencia por reexpresión: política conocida a la fecha frente a primera publicación.
    both = al.select("company_id", "date", "net_income_ttm").join(
        first.select("company_id", "date", pl.col("net_income_ttm").alias("ni_first")),
        on=["company_id", "date"],
    )
    both = both.filter(pl.col("net_income_ttm").is_not_null() & pl.col("ni_first").is_not_null())
    differs = (pl.col("net_income_ttm") - pl.col("ni_first")).abs() > 1e-6 * pl.col(
        "ni_first"
    ).abs().clip(1.0)
    restated = {
        "rows_both": both.height,
        "pct_rows_differ": round(float(both.select(differs.mean()).item() or 0) * 100, 2),
    }
    # Años con TTM de resultado neto utilizable por empresa (umbral del plan B: 4 años).
    years = (
        al.filter(pl.col("net_income_ttm_status") == "ok")
        .group_by("company_id")
        .agg((pl.col("date").n_unique() / 52).round(1).alias("years_net_income_ttm"))
        .sort("years_net_income_ttm")
    )
    last: dt.date = filings["available_at"].max()  # type: ignore[assignment]
    cutoff = last.replace(year=last.year - final_test_years)
    delays = (
        filings.filter(~pl.col("available_at_estimated"))
        .with_columns((pl.col("available_at") - pl.col("period_end")).dt.total_days().alias("d"))
        .filter(pl.col("available_at") < cutoff)
    )
    return {
        "by_year": by_year,
        "status": status,
        "restated": restated,
        "years": years,
        "n_companies": al["company_id"].n_unique(),
        "rows": al.height,
        "delay_p95_before_reserved": delays["d"].quantile(0.95) if delays.height else None,
        "estimated_available_at": int(filings["available_at_estimated"].sum()),
        "n_filings": filings.height,
        "max_staleness_days": params.max_staleness_days,
        "dec_dates": dec.height,
    }


def render(r: dict[str, object], interim_hash: str) -> str:
    yrs = r["years"]
    assert isinstance(yrs, pl.DataFrame)
    under = yrs.filter(pl.col("years_net_income_ttm") < 4)
    return "\n".join(
        [
            "# Cobertura de la alineación de fundamentales (FS-3)",
            "",
            f"Interim de fundamentales `{interim_hash}`. IBEX, fechas de decisión semanales, "
            "desde la primera publicación. **Con sesgo de supervivencia** (regla 3). "
            f"`max_staleness_days = {r['max_staleness_days']}` (ADR 0051, no se ha ajustado).",
            "",
            f"Filas: {r['rows']}; empresas: {r['n_companies']}; informes: {r['n_filings']} "
            f"({r['estimated_available_at']} con `available_at` estimado).",
            f"Percentil 95 del retraso observado antes del bloque reservado: "
            f"{r['delay_p95_before_reserved']} días (la regla de ADR 0051 usa el máximo con 122).",
            "",
            "## Por año",
            _md(r["by_year"]),  # type: ignore[arg-type]
            "",
            "## Estado de las cantidades (filas)",
            _md(r["status"]),  # type: ignore[arg-type]
            "",
            "## Reexpresiones",
            f"Filas con TTM de resultado neto en ambas políticas: {r['restated']['rows_both']}; "  # type: ignore[index]
            f"difieren en {r['restated']['pct_rows_differ']} % (versión conocida frente a "  # type: ignore[index]
            "primera publicación).",
            "",
            "## Años con TTM de resultado neto utilizable por empresa",
            f"Empresas por debajo de 4 años (`plan_b_min_years_fundamentals`): {under.height} "
            f"de {yrs.height}.",
            "",
            _md(yrs),
            "",
        ]
    )


def write(r: dict[str, object], interim_hash: str, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "coverage_report.md").write_text(render(r, interim_hash), encoding="utf8")
