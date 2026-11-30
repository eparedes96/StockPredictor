"""Informe de FS-4: cobertura por fecha, colinealidad, VIF y factores efectivos (ADR 0057).

Se mide **antes de entrenar** y sin ninguna métrica de modelo ni de target. Universo: miembros del
IBEX en fechas de decisión semanales, con sesgo de supervivencia (regla 3). Las correlaciones y el
VIF se calculan sobre el rango transversal por fecha (la normalización por defecto, ADR 0024),
con casos completos y solo empresas no financieras (las financieras tienen tres features).
Factores efectivos: autovalores de la matriz de correlación; ``k90`` = componentes para el 90 %
de la varianza y ``participation_ratio = (Σλ)² / Σλ²``. No hay umbral que cambie el diseño.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from stockpredictor.features import fundamentals as ff
from stockpredictor.features import technical
from stockpredictor.transform import fundamentals as fu
from stockpredictor.transform.normalize import rank_normalize
from stockpredictor.transform.panel import build_skeleton, sessions_table
from stockpredictor.transform.target import price_table

NON_FINANCIAL_ONLY = tuple(f for f in ff.FEATURE_NAMES if f not in ff.FINANCIAL_FEATURES)


def _md(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in df.iter_rows():
        out.append("| " + " | ".join("" if v is None else str(v) for v in r) + " |")
    return "\n".join(out)


def collinearity(df: pl.DataFrame, cols: list[str]) -> dict[str, object]:
    """Correlación, VIF y factores efectivos de ``cols`` con casos completos."""
    x = df.select(cols).drop_nulls()
    n = x.height
    if n < 5 * len(cols):
        return {"n": n, "corr": None, "vif": None, "eigen": None, "k90": None, "pr": None}
    a = x.to_numpy()
    corr = np.corrcoef(a, rowvar=False)
    inv = np.linalg.pinv(corr)
    vif = np.diag(inv)
    eig = np.sort(np.linalg.eigvalsh(corr))[::-1]
    share = np.cumsum(eig) / eig.sum()
    return {
        "n": n,
        "corr": pl.DataFrame(
            {"feature": cols, **{c: corr[:, i] for i, c in enumerate(cols)}}
        ).with_columns(pl.col(pl.Float64).round(2)),
        "vif": pl.DataFrame({"feature": cols, "vif": np.round(vif, 2)}),
        "eigen": [round(float(v), 3) for v in eig],
        "k90": int(np.searchsorted(share, 0.90) + 1),
        "pr": round(float(eig.sum() ** 2 / (eig**2).sum()), 2),
    }


def compute(
    reported: pl.DataFrame,
    prices: pl.DataFrame,
    intervals: pl.DataFrame,
    financial: set[str],
    params: fu.AlignParams,
    horizon_days: int,
    first_publication,
    min_names: int,
) -> dict[str, object]:
    ptab = price_table(prices)
    sess = sessions_table(ptab)
    cal = sess["date"].to_list()
    sk = build_skeleton(sess, intervals, horizon_days, "weekly").filter(pl.col("in_universe"))
    keys = sk.select("company_id", "date").filter(pl.col("date") >= first_publication)
    aligned = fu.align_fundamentals(reported, keys, cal, params)
    fe = ff.fundamental_features(aligned, financial).with_columns(
        pl.col("date").dt.year().alias("year")
    )
    # Cobertura: % de filas con la feature utilizable, por año (financieras y resto por separado).
    ok = lambda c: ((pl.col(f"{c}_status") == "ok").mean() * 100).round(1).alias(c)  # noqa: E731
    by_year = fe.group_by("year").agg(pl.len().alias("rows"), *[ok(c) for c in ff.FEATURE_NAMES])
    nonfin = fe.filter(~pl.col("is_financial"))
    all8 = pl.all_horizontal([pl.col(f).is_not_null() for f in ff.FEATURE_NAMES])
    by_year_all = (
        nonfin.group_by("year")
        .agg((all8.mean() * 100).round(1).alias("pct_all_8_nonfinancial"))
        .sort("year")
    )
    by_year = by_year.join(by_year_all, on="year", how="left").sort("year")
    status = (
        pl.concat(
            [
                fe.group_by(pl.col(f"{c}_status").alias("status"))
                .len()
                .with_columns(pl.lit(c).alias("feature"))
                for c in ff.FEATURE_NAMES
            ]
        )
        .pivot(on="status", index="feature", values="len")
        .fill_null(0)
    )
    # Cobertura por fecha frente a window_min_coverage (0,80 entre no financieras).
    per_date = nonfin.group_by("date").agg(
        pl.len().alias("n"), *[pl.col(c).is_not_null().mean().alias(c) for c in ff.FEATURE_NAMES]
    )
    low = per_date.select(
        *[(pl.col(c) < 0.80).sum().alias(c) for c in ff.FEATURE_NAMES],
        pl.len().alias("dates_total"),
    )
    # Colinealidad: rango transversal por fecha, no financieras.
    ranked = rank_normalize(
        nonfin.select("company_id", "date", *ff.FEATURE_NAMES), list(ff.FEATURE_NAMES), "date",
        min_names=min_names,
    )  # fmt: skip
    fund = collinearity(ranked, list(ff.FEATURE_NAMES))
    # Conjunto combinado con las ocho técnicas (candidato ridge_price_fund).
    adj = technical.adj_close_table(prices)
    tech = technical.feature_table(adj, sess).select(
        "company_id", "date", *technical.TECHNICAL_FEATURES
    )
    comb = nonfin.select("company_id", "date", *ff.FEATURE_NAMES).join(
        tech, on=["company_id", "date"], how="left"
    )
    comb_cols = [*technical.TECHNICAL_FEATURES, *ff.FEATURE_NAMES]
    comb_r = rank_normalize(comb, comb_cols, "date", min_names=min_names)
    both = collinearity(comb_r, comb_cols)
    return {
        "rows": fe.height,
        "n_companies": fe["company_id"].n_unique(),
        "n_financial": int(fe.filter(pl.col("is_financial"))["company_id"].n_unique()),
        "by_year": by_year,
        "status": status,
        "low_coverage_dates": low,
        "fund": fund,
        "combined": both,
        "max_staleness_days": params.max_staleness_days,
    }


def _coll_md(title: str, c: dict[str, object]) -> list[str]:
    if c["corr"] is None:
        return [f"### {title}", "", f"Casos completos insuficientes (n = {c['n']}).", ""]
    return [
        f"### {title}",
        "",
        f"Casos completos: {c['n']}. Factores efectivos: **k90 = {c['k90']}** componentes para el "
        f"90 % de la varianza; razón de participación = {c['pr']}.",
        f"Autovalores: {c['eigen']}.",
        "",
        "Correlación (rango transversal por fecha):",
        "",
        _md(c["corr"]),  # type: ignore[arg-type]
        "",
        "VIF:",
        "",
        _md(c["vif"]),  # type: ignore[arg-type]
        "",
    ]


def render(r: dict[str, object], interim_hash: str) -> str:
    return "\n".join(
        [
            "# Features de fundamentales: cobertura y colinealidad (FS-4)",
            "",
            f"Interim de fundamentales `{interim_hash}`. IBEX, fechas de decisión semanales. "
            "**Con sesgo de supervivencia** (regla 3). Sin ninguna métrica de modelo ni de target. "
            f"`max_staleness_days = {r['max_staleness_days']}` (ADR 0051). Valoraciones apagadas.",
            "",
            f"Filas: {r['rows']}; empresas: {r['n_companies']} (financieras: {r['n_financial']}).",
            "",
            "## Cobertura por año (% de filas con la feature en estado `ok`)",
            "",
            _md(r["by_year"]),  # type: ignore[arg-type]
            "",
            "## Estados por feature (filas)",
            "",
            _md(r["status"]),  # type: ignore[arg-type]
            "",
            "## Fechas con cobertura < 0,80 (`window_min_coverage`) entre no financieras",
            "",
            _md(r["low_coverage_dates"]),  # type: ignore[arg-type]
            "",
            "## Colinealidad",
            "",
            *_coll_md("Las ocho de fundamentales (`ridge_fund`)", r["fund"]),  # type: ignore[arg-type]
            *_coll_md("Dieciséis: técnicas + fundamentales (`ridge_price_fund`)", r["combined"]),  # type: ignore[arg-type]
        ]
    )


def write(r: dict[str, object], interim_hash: str, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "features_report.md").write_text(render(r, interim_hash), encoding="utf8")
