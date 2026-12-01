"""Muestra estratificada de cierres reales y tasa de aciertos (ADR 0065, ``verify-closes``).

No descarga nada: genera la lista de (empresa, fecha) que hay que contrastar a mano o con una
fuente independiente, y calcula la tasa de aciertos de los puntos ya contrastados. La muestra se
reparte por épocas y garantiza mínimos de empresas, financieras, fechas anteriores a un split y
salidas del índice (``configs/valuation.yaml``, ``verification``). Determinista con la semilla.
"""

from __future__ import annotations

import random
from typing import Any

import polars as pl

from stockpredictor.transform import valuation as tv
from stockpredictor.validation import checks_l4

POINT_COLUMNS = (
    "kind",
    "company_id",
    "date",
    "value",
    "source",
    "source_ref",
    "source_independent_of",
)
STRATA_COLUMNS = ("epoch", "is_financial", "split_after", "exited", "close_raw_origin")


def _epoch_expr(epochs: list[int]) -> pl.Expr:
    expr = pl.lit(0)
    for i, y in enumerate(epochs):
        expr = pl.when(pl.col("date").dt.year() >= y).then(pl.lit(i)).otherwise(expr)
    return expr.alias("epoch")


def _candidates(tables: dict[str, pl.DataFrame], cfg: dict[str, Any], seed: int) -> pl.DataFrame:
    px = tables["prices_daily"]
    if "close_raw_origin" not in px.columns:
        px = px.with_columns(pl.lit(None, dtype=pl.String).alias("close_raw_origin"))
    c = px.filter(pl.col("close_raw").is_not_null()).select(
        "company_id", "date", "close_raw_origin"
    )
    if c.height == 0:
        return c
    comp = tables.get("companies")
    fin = (
        set(comp.filter(pl.col("is_financial").fill_null(False))["company_id"].to_list())
        if comp is not None
        else set()
    )
    mem = tables["index_membership"]
    current = set(mem.filter(pl.col("valid_to").is_null())["company_id"].to_list())
    sp = tv.splits_table(tables.get("price_adjustment_events"))
    last_split = sp.group_by("company_id").agg(pl.col("ex_date").max().alias("last_split"))
    c = (
        c.join(last_split, on="company_id", how="left")
        .with_columns(
            _epoch_expr(list(cfg["epochs"])),
            pl.col("company_id").is_in(sorted(fin)).alias("is_financial"),
            (pl.col("last_split").is_not_null() & (pl.col("last_split") > pl.col("date"))).alias(
                "split_after"
            ),
            (~pl.col("company_id").is_in(sorted(current))).alias("exited"),
        )
        .drop("last_split")
    )
    k = int(cfg["max_candidates_per_company_epoch"])
    rng = random.Random(seed)
    keep: list[pl.DataFrame] = []
    for _key, g in c.group_by(["company_id", "epoch"], maintain_order=True):
        idx = list(range(g.height))
        rng.shuffle(idx)
        keep.append(g[sorted(idx[:k])])
    return pl.concat(keep).sort("company_id", "date")


def build_sample(
    tables: dict[str, pl.DataFrame], n: int, seed: int, cfg: dict[str, Any]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """``(muestra, cobertura)``: la muestra trae ``POINT_COLUMNS`` (valor vacío) y los estratos."""
    cand = _candidates(tables, cfg, seed)
    rows = cand.to_dicts()
    rng = random.Random(seed)
    rng.shuffle(rows)
    chosen: list[dict[str, Any]] = []
    used: set[tuple[Any, Any]] = set()
    per_company: dict[str, int] = {}

    def pick(pred: Any, k: int) -> None:
        while k > 0:
            pool = [r for r in rows if (r["company_id"], r["date"]) not in used and pred(r)]
            if not pool:
                return
            least = min(per_company.get(r["company_id"], 0) for r in pool)
            r = next(r for r in pool if per_company.get(r["company_id"], 0) == least)
            chosen.append(r)
            used.add((r["company_id"], r["date"]))
            per_company[r["company_id"]] = per_company.get(r["company_id"], 0) + 1
            k -= 1

    def count(pred: Any) -> int:
        return sum(1 for r in chosen if pred(r))

    needs = (
        ("financial", lambda r: r["is_financial"], int(cfg["min_financial"])),
        ("split_after", lambda r: r["split_after"], int(cfg["min_split_after"])),
        ("exited", lambda r: r["exited"], int(cfg["min_exited"])),
    )
    for _name, pred, need in needs:
        pick(pred, max(0, need - count(pred)))
    n_epochs = len(cfg["epochs"])
    guard = 0
    while len(chosen) < n and guard < 10 * n + 10:
        guard += 1
        e = min(range(n_epochs), key=lambda i: (count(lambda r, i=i: r["epoch"] == i), i))
        before = len(chosen)
        pick(lambda r, e=e: r["epoch"] == e, 1)
        if len(chosen) == before:  # época sin candidatos: cualquiera
            pick(lambda r: True, 1)
            if len(chosen) == before:
                break
    sample = pl.DataFrame(
        chosen,
        schema={
            "company_id": pl.String,
            "date": pl.Date,
            "close_raw_origin": pl.String,
            "epoch": pl.Int64,
            "is_financial": pl.Boolean,
            "split_after": pl.Boolean,
            "exited": pl.Boolean,
        },
    ).sort("epoch", "company_id", "date")
    sample = sample.with_columns(
        pl.lit("close_raw").alias("kind"),
        pl.lit(None, dtype=pl.Float64).alias("value"),
        pl.lit(None, dtype=pl.String).alias("source"),
        pl.lit(None, dtype=pl.String).alias("source_ref"),
        pl.lit(None, dtype=pl.String).alias("source_independent_of"),
    )
    sample = sample.select(*POINT_COLUMNS, *STRATA_COLUMNS)
    cov: dict[str, Any] = {
        "n": sample.height,
        "requested": n,
        "companies": sample["company_id"].n_unique(),
        "financial": int(sample["is_financial"].sum()),
        "split_after": int(sample["split_after"].sum()),
        "exited": int(sample["exited"].sum()),
        "per_epoch": {int(e): int(c) for e, c in sample.group_by("epoch").len().iter_rows()},
        "candidates": cand.height,
    }
    unmet = []
    if cov["n"] < n:
        unmet.append(f"solo hay candidatos para {cov['n']} de {n} puntos")
    for key, need, label in (
        ("companies", int(cfg["min_companies"]), "empresas distintas"),
        ("financial", int(cfg["min_financial"]), "entidades financieras"),
        ("split_after", int(cfg["min_split_after"]), "puntos anteriores a un split"),
        ("exited", int(cfg["min_exited"]), "salidas del índice"),
    ):
        if cov[key] < need:
            unmet.append(f"{label}: {cov[key]} < {need}")
    cov["unmet"] = unmet
    return sample, cov


def hit_report(
    points: pl.DataFrame,
    tables: dict[str, pl.DataFrame],
    th: dict[str, Any],
    price_provider: str | None = None,
) -> dict[str, Any]:
    """Tasa de aciertos de los puntos ``close_raw`` frente al ``close_raw`` del paquete."""
    pts = points.filter(
        (pl.col("kind") == "close_raw") & pl.col("value").is_not_null()
    ).with_columns(
        pl.col("source").fill_null("sin fuente"),
        pl.col("source_independent_of").cast(pl.String),
    )
    findings, m = checks_l4.check_verification(
        pts, tables["prices_daily"], None, th, price_provider
    )
    n_ok = int(m["n_verified_close_raw"])
    n_cmp = int(m["n_verification_close_compared"])
    rate = n_ok / n_cmp if n_cmp else 0.0
    sample_ok = n_cmp >= int(th["min_verification_sample"])
    rate_ok = n_cmp > 0 and rate >= float(th["min_verification_hit_rate"])
    errs = int(m["n_verification_close_errors"])
    return {
        "points_given": points.height,
        "compared": n_cmp,
        "hits": n_ok,
        "hit_rate": rate,
        "errors_over_error_tolerance": errs,
        "min_sample": int(th["min_verification_sample"]),
        "min_hit_rate": float(th["min_verification_hit_rate"]),
        "min_verified": int(th["min_verified_real_closes"]),
        "meets_sample": sample_ok,
        "meets_hit_rate": rate_ok,
        "meets_min_verified": n_ok >= int(th["min_verified_real_closes"]),
        "meets_all": sample_ok
        and rate_ok
        and errs == 0
        and n_ok >= int(th["min_verified_real_closes"]),
        "findings": [f.render() for f in findings],
    }


def render_report(rep: dict[str, Any]) -> str:
    ok = "CUMPLE" if rep["meets_all"] else "NO CUMPLE"
    lines = [
        f"# Verificación de cierres reales: {ok}",
        "",
        f"- Puntos comparables: {rep['compared']} (mínimo {rep['min_sample']}).",
        f"- Aciertos: {rep['hits']} (mínimo {rep['min_verified']}); tasa {rep['hit_rate']:.1%} "
        f"(mínimo {rep['min_hit_rate']:.0%}).",
        f"- Errores por encima de la tolerancia de error: {rep['errors_over_error_tolerance']}.",
        "",
        "La muestra no certifica toda la serie: solo estima la tasa de error del `close_raw`.",
    ]
    if rep["findings"]:
        lines += ["", "## Hallazgos", *rep["findings"]]
    return "\n".join(lines) + "\n"
