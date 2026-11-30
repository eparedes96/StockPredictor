"""Features de fundamentales (FS-4, ADR 0057): lista cerrada del ADR 0051 sobre la salida de FS-3.

Entrada: la tabla de ``transform.fundamentals.align_fundamentals`` (TTM, TTM de hace un año,
saldos ``t0/t6/t12`` y estados por cantidad, ya alineados por ``available_at``). Este módulo **no
une tablas por fecha** (CLAUDE.md §4): solo calcula razones fila a fila. Solo polars.

Lista cerrada (``configs/preregistered.yaml``, ``phase2_signal.fundamentals``); ninguna se añade
después de ver una métrica:

* ``roe_ttm = resultado_neto_ttm / media(patrimonio t0, t6, t12)``;
  ``roa_ttm`` y ``accruals_to_assets`` usan la media de activos. La media es de los balances
  disponibles (3, 2 o 1; ADR 0004) y la fila registra cuántos (``avg_n_equity``, ``avg_n_assets``).
* ``net_margin_ttm = resultado_neto_ttm / ingresos_ttm``.
* ``debt_to_assets = deuda_financiera_t0 / activos_t0``.
* ``revenue_growth_yoy = ingresos_ttm / ingresos_ttm_hace_1_año - 1``.
* ``net_income_growth_yoy = (RN_ttm - RN_ttm_hace_1_año) / |RN_ttm_hace_1_año|``.
* ``accruals_to_assets = (RN_ttm - flujo_caja_operativo_ttm) / media(activos)``.
* ``days_since_report``: días naturales desde el ``available_at`` del último informe vigente.

Nulos: cada feature lleva ``<feature>_status`` (``ok``, ``no_report``, ``stale``,
``not_applicable``, ``insufficient_history``, ``extraction_error``, ``not_reported`` o
``denominator_non_positive``). Un denominador ≤ 0 da ``NaN`` (nulo) más ese estado, nunca ``inf``.
Entidades financieras (bancos y aseguradoras): solo ``roe_ttm``, ``net_income_growth_yoy`` y
``days_since_report``; el resto es ``not_applicable``. Las valoraciones (P/E, P/B, P/S, dividend
yield) **no existen** aquí (regla 4, ADR 0013). El sector histórico tampoco es feature.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import polars as pl

FEATURE_NAMES = (
    "roe_ttm",
    "roa_ttm",
    "net_margin_ttm",
    "debt_to_assets",
    "revenue_growth_yoy",
    "net_income_growth_yoy",
    "accruals_to_assets",
    "days_since_report",
)
FINANCIAL_FEATURES = ("roe_ttm", "net_income_growth_yoy", "days_since_report")
ST_OK = "ok"
ST_NO_REPORT = "no_report"
ST_STALE = "stale"
ST_DENOMINATOR = "denominator_non_positive"
ST_NOT_APPLICABLE = "not_applicable"
STATUSES = (
    ST_OK,
    ST_NO_REPORT,
    ST_STALE,
    ST_NOT_APPLICABLE,
    "insufficient_history",
    "extraction_error",
    "not_reported",
    ST_DENOMINATOR,
)
STATUS_COLUMNS = tuple(f"{f}_status" for f in FEATURE_NAMES)
AUX_COLUMNS = ("is_financial", "avg_n_equity", "avg_n_assets")
OUTPUT_COLUMNS = ("company_id", "date", *AUX_COLUMNS, *FEATURE_NAMES, *STATUS_COLUMNS)

# Columnas de ``align_fundamentals`` que se consumen.
REQUIRED_INPUT = (
    "company_id",
    "date",
    "has_report",
    "is_stale",
    "days_since_report",
    "net_income_ttm",
    "net_income_ttm_1y_ago",
    "revenue_ttm",
    "revenue_ttm_1y_ago",
    "operating_cash_flow_ttm",
    "total_assets_t0",
    "total_assets_t6",
    "total_assets_t12",
    "equity_t0",
    "equity_t6",
    "equity_t12",
    "financial_debt_t0",
    "net_income_ttm_status",
    "net_income_ttm_1y_ago_status",
    "revenue_ttm_status",
    "revenue_ttm_1y_ago_status",
    "operating_cash_flow_ttm_status",
    "total_assets_t0_status",
    "equity_t0_status",
    "financial_debt_t0_status",
)

# Estados de entrada que ``_inputs_status`` propaga, en orden de prioridad (como transform).
_PRIORITY = ("not_applicable", "insufficient_history", "extraction_error", "not_reported")


def load_spec(config_dir: Path | None = None) -> dict[str, Any]:
    """Bloque firmado de fundamentales; falla si el código y el pre-registro no coinciden."""
    from stockpredictor.evaluation import preregistration as pre

    block = pre.load_phase2(config_dir) if config_dir else pre.load_phase2()
    spec: dict[str, Any] = block["fundamentals"]
    if tuple(spec["features"]) != FEATURE_NAMES:
        raise ValueError(
            f"features del código {FEATURE_NAMES} != pre-registro {tuple(spec['features'])}"
        )
    fin = spec["financial_entities"]
    if tuple(fin["features"]) != FINANCIAL_FEATURES:
        raise ValueError("features de entidades financieras distintas del pre-registro")
    if set(fin["not_applicable_features"]) != set(FEATURE_NAMES) - set(FINANCIAL_FEATURES):
        raise ValueError("not_applicable_features distinto del pre-registro")
    if spec["valuation_features"] != "disabled":
        raise ValueError("las valoraciones deben seguir apagadas (regla 4, ADR 0013)")
    return spec


def _avg(concept: str) -> tuple[pl.Expr, pl.Expr]:
    """Media de los saldos disponibles t0, t6 y t12 y su número (ADR 0004). Exige t0."""
    cols = [pl.col(f"{concept}_t{k}") for k in (0, 6, 12)]
    n = pl.sum_horizontal(*[c.is_not_null().cast(pl.UInt8) for c in cols])
    has0 = cols[0].is_not_null()
    return (
        pl.when(has0).then(pl.mean_horizontal(*cols)).otherwise(None),
        pl.when(has0).then(n).otherwise(0).cast(pl.UInt8),
    )


def _inputs_status(cols: Iterable[str]) -> pl.Expr:
    cols = list(cols)
    expr: Any = pl.when(pl.lit(False)).then(pl.lit(ST_OK))
    for s in _PRIORITY:
        expr = expr.when(pl.any_horizontal(*[pl.col(c) == s for c in cols])).then(pl.lit(s))
    out: pl.Expr = expr.otherwise(pl.lit(ST_OK))
    return out


def _ratio(num: pl.Expr, den: pl.Expr) -> pl.Expr:
    """``num / den`` solo con ``den > 0``; en otro caso nulo (nunca ``inf``)."""
    return pl.when(den > 0).then(num / den).otherwise(None)


def fundamental_features(aligned: pl.DataFrame, financial: set[str]) -> pl.DataFrame:
    """Las ocho features de ADR 0051 y sus estados, una fila por ``(company_id, date)``.

    ``aligned``: salida de ``align_fundamentals``. ``financial``: ``company_id`` de bancos y
    aseguradoras (``data/reference/financial_entities.csv``).
    """
    missing = [c for c in REQUIRED_INPUT if c not in aligned.columns]
    if missing:
        raise ValueError(f"faltan columnas de la alineación: {missing}")
    eq, eq_n = _avg("equity")
    assets, assets_n = _avg("total_assets")
    df = aligned.with_columns(
        pl.col("company_id").is_in(sorted(financial)).alias("is_financial"),
        eq.alias("_equity_avg"),
        assets.alias("_assets_avg"),
        eq_n.alias("avg_n_equity"),
        assets_n.alias("avg_n_assets"),
    )
    ni, ni1 = pl.col("net_income_ttm"), pl.col("net_income_ttm_1y_ago")
    spec: dict[str, tuple[pl.Expr, pl.Expr, list[str]]] = {
        # nombre: (valor, denominador, columnas de estado de entrada)
        "roe_ttm": (ni, pl.col("_equity_avg"), ["net_income_ttm_status", "equity_t0_status"]),
        "roa_ttm": (ni, pl.col("_assets_avg"), ["net_income_ttm_status", "total_assets_t0_status"]),
        "net_margin_ttm": (
            ni,
            pl.col("revenue_ttm"),
            ["net_income_ttm_status", "revenue_ttm_status"],
        ),
        "debt_to_assets": (
            pl.col("financial_debt_t0"),
            pl.col("total_assets_t0"),
            ["financial_debt_t0_status", "total_assets_t0_status"],
        ),
        "revenue_growth_yoy": (
            pl.col("revenue_ttm") - pl.col("revenue_ttm_1y_ago"),
            pl.col("revenue_ttm_1y_ago"),
            ["revenue_ttm_status", "revenue_ttm_1y_ago_status"],
        ),
        "net_income_growth_yoy": (
            ni - ni1,
            ni1.abs(),
            ["net_income_ttm_status", "net_income_ttm_1y_ago_status"],
        ),
        "accruals_to_assets": (
            ni - pl.col("operating_cash_flow_ttm"),
            pl.col("_assets_avg"),
            [
                "net_income_ttm_status",
                "operating_cash_flow_ttm_status",
                "total_assets_t0_status",
            ],
        ),
    }
    values: list[pl.Expr] = []
    status: list[pl.Expr] = []
    for name, (num, den, st_cols) in spec.items():
        fin_na = pl.col("is_financial") & pl.lit(name not in FINANCIAL_FEATURES)
        in_status = _inputs_status(st_cols)
        ok_inputs = in_status == ST_OK
        status.append(
            pl.when(fin_na)
            .then(pl.lit(ST_NOT_APPLICABLE))
            .when(~pl.col("has_report"))
            .then(pl.lit(ST_NO_REPORT))
            .when(pl.col("is_stale"))
            .then(pl.lit(ST_STALE))
            .when(~ok_inputs)
            .then(in_status)
            .when(den.is_null() | num.is_null())
            .then(pl.lit("not_reported"))
            .when(~(den > 0))
            .then(pl.lit(ST_DENOMINATOR))
            .otherwise(pl.lit(ST_OK))
            .alias(f"{name}_status")
        )
        ratio = _ratio(num, den)
        values.append(
            pl.when(~fin_na & pl.col("has_report") & ~pl.col("is_stale") & ok_inputs)
            .then(ratio)
            .otherwise(None)
            .alias(name)
        )
    # revenue_growth_yoy = (a - b) / b = a / b - 1 (misma cifra, sin dividir dos veces).
    # days_since_report: definido si hay informe, también obsoleto (es lo que se informa).
    has = pl.col("has_report")
    out = df.with_columns(
        *values,
        pl.when(has)
        .then(pl.col("days_since_report").cast(pl.Float64))
        .otherwise(None)
        .alias("days_since_report"),
        *status,
        pl.when(has)
        .then(pl.lit(ST_OK))
        .otherwise(pl.lit(ST_NO_REPORT))
        .alias("days_since_report_status"),
    )
    return out.select(OUTPUT_COLUMNS).sort("company_id", "date")
