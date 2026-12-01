"""L2: integridad dentro de cada tabla (claves, intervalos, versiones). Solo polars."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

import polars as pl

from stockpredictor.quality import input_spec as sp
from stockpredictor.validation.findings import ERROR, WARNING, Finding, examples_from

TICKER_LIKE = re.compile(r"^[A-Z0-9]{1,5}([.\-][A-Z]{1,3})?$")


def _f(
    code: str,
    sev: str,
    table: str,
    msg: str,
    df: pl.DataFrame | None = None,
    cols: list[str] | None = None,
    fix: str = "",
) -> Finding | None:
    n = df.height if df is not None else 1
    if df is not None and n == 0:
        return None
    ex = []
    if df is not None and cols:
        ex = examples_from(
            [", ".join(f"{c}={r[c]}" for c in cols) for r in df.head(5).iter_rows(named=True)]
        )
    return Finding("L2", code, sev, table, msg, count=n, examples=ex, fix=fix)


def duplicate_keys(name: str, df: pl.DataFrame) -> Finding | None:
    key = [c for c in sp.TABLES[name].key if c in df.columns]
    dup = df.filter(pl.struct(key).is_duplicated()).select(key).unique().sort(key)
    return _f(
        "DUPLICATE_KEY",
        ERROR,
        name,
        f"clave repetida ({', '.join(key)})",
        dup,
        key,
        "Deja una sola fila por clave.",
    )


def membership_checks(df: pl.DataFrame, manifest: dict[str, Any]) -> list[Finding | None]:
    out: list[Finding | None] = []
    wrong = df.filter(pl.col("index_id") != manifest["index_id"])
    out.append(
        _f(
            "MEMBERSHIP_OTHER_INDEX",
            ERROR,
            "index_membership",
            f"index_id distinto del declarado ({manifest['index_id']})",
            wrong,
            ["company_id", "index_id"],
            "Un paquete es de un solo índice.",
        )
    )
    d = df.sort(["company_id", "index_id", "valid_from"]).with_columns(
        pl.col("valid_to").fill_null(dt.date(9999, 12, 31)).alias("_to")
    )
    prev_to = d.group_by(["company_id", "index_id"], maintain_order=True).agg(
        pl.col("valid_from"), pl.col("_to")
    )
    rows = []
    for r in prev_to.iter_rows(named=True):
        for i in range(1, len(r["valid_from"])):
            if r["valid_from"][i] <= r["_to"][i - 1]:
                rows.append({"company_id": r["company_id"], "valid_from": r["valid_from"][i]})
    out.append(
        _f(
            "MEMBERSHIP_OVERLAP",
            ERROR,
            "index_membership",
            "intervalos de una misma empresa que se solapan",
            pl.DataFrame(rows) if rows else None,
            ["company_id", "valid_from"],
            "Une o recorta los intervalos: una empresa no entra dos veces a la vez.",
        )
        if rows
        else None
    )
    if "announcement_date" in df.columns and "effective_date" in df.columns:
        late = df.filter(pl.col("announcement_date") > pl.col("effective_date"))
        out.append(
            _f(
                "MEMBERSHIP_ANNOUNCED_AFTER_EFFECTIVE",
                WARNING,
                "index_membership",
                "anuncio posterior a la fecha efectiva",
                late,
                ["company_id", "announcement_date", "effective_date"],
            )
        )
    if df["valid_to"].is_null().all() and df["company_id"].n_unique() > 1:
        out.append(
            Finding(
                "L2",
                "MEMBERSHIP_NO_EXITS",
                WARNING,
                "index_membership",
                "ninguna empresa tiene baja: parece solo la composición actual",
                fix="Incluye las bajas; si no existen, todo resultado lleva la etiqueta de sesgo.",
            )
        )
    return out


def companies_checks(df: pl.DataFrame, manifest: dict[str, Any]) -> list[Finding | None]:
    out: list[Finding | None] = []
    out.append(
        _f(
            "COMPANY_OTHER_MARKET",
            ERROR,
            "companies",
            f"market_id distinto del declarado ({manifest['market_id']})",
            df.filter(pl.col("market_id") != manifest["market_id"]),
            ["company_id", "market_id"],
        )
    )
    out.append(
        _f(
            "COMPANY_OTHER_CURRENCY",
            ERROR,
            "companies",
            f"divisa distinta de la declarada ({manifest['currency']})",
            df.filter(pl.col("currency") != manifest["currency"]),
            ["company_id", "currency"],
            "Un paquete es de una sola divisa.",
        )
    )
    tick = df.filter(pl.col("company_id").str.contains(TICKER_LIKE.pattern))
    out.append(
        _f(
            "COMPANY_ID_LOOKS_LIKE_TICKER",
            WARNING,
            "companies",
            "company_id con forma de ticker (identidad inestable)",
            tick,
            ["company_id"],
            "Usa un identificador estable (p. ej. es_inditex) y mapea el ticker aparte.",
        )
    )
    return out


def prices_checks(df: pl.DataFrame) -> list[Finding | None]:
    out: list[Finding | None] = []
    out.append(
        _f(
            "PRICES_CLOSE_OUTSIDE_RANGE",
            WARNING,
            "prices_daily",
            "cierre fuera del rango [low, high]",
            df.filter(
                (pl.col("close_split_adjusted") > pl.col("high") * 1.0001)
                | (pl.col("close_split_adjusted") < pl.col("low") * 0.9999)
            ),
            ["company_id", "date"],
        )
    )
    return out


def fundamentals_checks(df: pl.DataFrame) -> list[Finding | None]:
    out: list[Finding | None] = []
    key = ["company_id", "scope", "period_end", "concept"]
    g = df.group_by(key).agg(
        pl.col("version").sort().alias("v"),
        pl.col("available_at").sort_by("version").alias("a"),
        pl.col("version").n_unique().alias("nv"),
        pl.len().alias("n"),
    )
    gaps = g.filter(
        (pl.col("n") != pl.col("nv"))
        | (pl.col("v").list.first() != 0)
        | (pl.col("v").list.last() != pl.col("n") - 1)
    )
    out.append(
        _f(
            "FUNDAMENTALS_VERSION_GAP",
            ERROR,
            "fundamentals_reported",
            "versiones no consecutivas desde 0 (o repetidas)",
            gaps.select(key),
            key,
            "La primera cifra publicada es la versión 0; cada reexpresión suma 1.",
        )
    )
    unordered = g.filter(
        pl.col("a")
        .list.eval(pl.element().diff().drop_nulls().min() < pl.duration(days=0))
        .list.first()
        .fill_null(False)
    )
    out.append(
        _f(
            "FUNDAMENTALS_VERSION_DATE_ORDER",
            ERROR,
            "fundamentals_reported",
            "una versión posterior con available_at anterior a la previa",
            unordered.select(key),
            key,
            "Una reexpresión no puede conocerse antes que la cifra original.",
        )
    )
    first = df.filter(pl.col("version") == 0).select(key + [pl.col("value").alias("_v0")])
    later = df.filter(pl.col("version") > 0).join(first, on=key, how="left")
    bad = later.filter(
        pl.col("first_release_value").is_not_null()
        & pl.col("_v0").is_not_null()
        & (
            (pl.col("first_release_value") - pl.col("_v0")).abs()
            > 1e-6 * pl.col("_v0").abs().clip(1.0, None)
        )
    )
    out.append(
        _f(
            "FUNDAMENTALS_FIRST_RELEASE_MISMATCH",
            WARNING,
            "fundamentals_reported",
            "first_release_value distinto del valor de la versión 0",
            bad,
            key + ["version"],
        )
    )
    return out


def check_integrity(tables: dict[str, pl.DataFrame], manifest: dict[str, Any]) -> list[Finding]:
    out: list[Finding | None] = []
    for name, df in tables.items():
        out.append(duplicate_keys(name, df))
    if "index_membership" in tables:
        out += membership_checks(tables["index_membership"], manifest)
    if "companies" in tables:
        out += companies_checks(tables["companies"], manifest)
    if "prices_daily" in tables:
        out += prices_checks(tables["prices_daily"])
    if "fundamentals_reported" in tables:
        out += fundamentals_checks(tables["fundamentals_reported"])
    return [f for f in out if f is not None]
