"""Informe de cobertura de las features técnicas (CV-3, ADR 0041).

Responde, sobre el interim de precios: % de nulos por feature (toda la vida de cotización y solo
miembros del índice en ``t``), por año y por ``price_quality``, y cuántas filas utilizables quedan
por horizonte tras el warm-up (miembro en ``t``, etiqueta madura, ``y_cs`` válido y las 8
features presentes). Todo con sesgo de supervivencia (sin deslistadas sin precio) y con las filas
``split_only``/``close_only`` sin features (sin ``adj_close``).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from stockpredictor.features import technical
from stockpredictor.transform import target
from stockpredictor.transform.panel import build_skeleton, membership_flag, sessions_table

FEATS = technical.TECHNICAL_FEATURES


@dataclass
class Coverage:
    by_feature: pl.DataFrame
    by_year: pl.DataFrame
    by_quality: pl.DataFrame
    usable: pl.DataFrame
    usable_by_year: pl.DataFrame
    meta: dict[str, object]

    def markdown(self) -> str:
        return render(self)


def _pct_null_exprs() -> list[pl.Expr]:
    return [(pl.col(f).is_null().mean() * 100).round(2).alias(f) for f in FEATS]


def compute(
    prices: pl.DataFrame,
    intervals: pl.DataFrame,
    prices_from: dt.date,
    horizons: dict[int, str],
    meta: dict[str, object] | None = None,
) -> Coverage:
    """``prices``: tabla ``prices_daily`` del interim (con ``price_quality``)."""
    px = prices.filter(pl.col("date") >= prices_from)
    quality = px.select("company_id", "date", "price_quality")
    adj = px.select(
        "company_id",
        "date",
        pl.when(pl.col("adj_close") > 0)
        .then(pl.col("adj_close"))
        .otherwise(None)
        .alias("adj_close"),
    )
    ptab = target.price_table(px)
    sessions = sessions_table(ptab)
    feats = technical.feature_table(adj, sessions)

    # vida de cotización de cada empresa (primera a última sesión con algún precio)
    life = ptab.group_by("company_id").agg(first=pl.col("date").min(), last=pl.col("date").max())
    g = (
        feats.join(life, on="company_id")
        .filter((pl.col("date") >= pl.col("first")) & (pl.col("date") <= pl.col("last")))
        .join(quality, on=["company_id", "date"], how="left")
        .with_columns(pl.col("price_quality").fill_null("no_price"), year=pl.col("date").dt.year())
    )
    members = membership_flag(sessions, intervals).filter(pl.col("in_universe"))
    gm = g.join(members.select("company_id", "si"), on=["company_id", "si"], how="inner")

    life_row = g.select(
        pl.lit("vida de cotización").alias("población"), pl.len().alias("n"), *_pct_null_exprs()
    )
    mem_row = gm.select(
        pl.lit("miembros del índice en t").alias("población"),
        pl.len().alias("n"),
        *_pct_null_exprs(),
    )
    by_feature = pl.concat([life_row, mem_row])
    by_year = gm.group_by("year").agg(pl.len().alias("n"), *_pct_null_exprs()).sort("year")
    by_quality = (
        gm.group_by("price_quality")
        .agg(pl.len().alias("n"), *_pct_null_exprs())
        .sort("price_quality")
    )

    usable_rows: list[dict[str, object]] = []
    year_rows: list[pl.DataFrame] = []
    for h, freq in horizons.items():
        skel = build_skeleton(sessions, intervals, h, freq)
        skel = skel.filter(pl.col("label_available") & pl.col("in_universe"))
        t = target.compute_target(skel, ptab, events=None, exit_events=None, min_names=1)
        t = t.join(feats.select("company_id", "si", *FEATS), on=["company_id", "si"], how="left")
        all_feats = pl.all_horizontal([pl.col(f).is_not_null() for f in FEATS])
        t = t.with_columns(
            has_y=pl.col("y_cs").is_not_null(),
            has_all=all_feats,
            usable=pl.col("y_cs").is_not_null() & all_feats,
            year=pl.col("date").dt.year(),
        )
        usable_rows.append(
            {
                "horizon_days": h,
                "frequency": freq,
                "decision_dates": t["date"].n_unique(),
                "member_rows": t.height,
                "with_target": int(t["has_y"].sum()),
                "with_8_features": int(t["has_all"].sum()),
                "usable": int(t["usable"].sum()),
                "usable_pct_of_member_rows": round(100 * float(t["usable"].mean()), 2),  # type: ignore[arg-type]
                "first_usable_date": t.filter(pl.col("usable"))["date"].min(),
            }
        )
        year_rows.append(
            t.group_by("year")
            .agg(
                pl.len().alias("member_rows"),
                pl.col("usable").sum().alias("usable"),
                pl.col("date").filter(pl.col("usable")).n_unique().alias("dates_usable"),
            )
            .with_columns(horizon_days=pl.lit(h))
            .sort("year")
        )
    return Coverage(
        by_feature=by_feature,
        by_year=by_year,
        by_quality=by_quality,
        usable=pl.DataFrame(usable_rows),
        usable_by_year=pl.concat(year_rows).select(
            "horizon_days", "year", "member_rows", "usable", "dates_usable"
        ),
        meta=dict(meta or {}),
    )


def _md_table(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.iter_rows():
        out.append("| " + " | ".join("" if v is None else str(v) for v in row) + " |")
    return "\n".join(out)


def render(c: Coverage) -> str:
    meta = "\n".join(f"- `{k}`: {v}" for k, v in c.meta.items())
    return f"""# Cobertura de las features técnicas (CV-3)

**Con sesgo de supervivencia** (sin precios de las deslistadas que Yahoo no conserva; ver
`docs/limitaciones.md`). Cifras de nulos en % de filas (empresa, sesión); un nulo es warm-up, hueco
de precio o fila sin `adj_close`.

{meta}

## % nulos por feature
{_md_table(c.by_feature)}

## % nulos por año (miembros del índice en t)
{_md_table(c.by_year)}

## % nulos por `price_quality` (miembros del índice en t)
`split_only` y `close_only` no tienen `adj_close`: sus técnicas son nulas por diseño (regla 4).
`no_price` = miembro sin precio ese día.
{_md_table(c.by_quality)}

## Filas utilizables por horizonte
Utilizable = miembro en t, etiqueta madura, `y_cs` válido y las 8 features presentes.
{_md_table(c.usable)}

### Por año
{_md_table(c.usable_by_year)}
"""


def write(c: Coverage, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    c.by_feature.write_csv(out_dir / "nulos_por_feature.csv")
    c.by_year.write_csv(out_dir / "nulos_por_anio.csv")
    c.by_quality.write_csv(out_dir / "nulos_por_price_quality.csv")
    c.usable.write_csv(out_dir / "filas_utilizables.csv")
    c.usable_by_year.write_csv(out_dir / "filas_utilizables_por_anio.csv")
    (out_dir / "cobertura.md").write_text(c.markdown(), encoding="utf8")
