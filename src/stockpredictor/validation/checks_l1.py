"""L1: esquema y dominios de cada tabla (pandera.polars, ``quality/input_schemas.py``)."""

from __future__ import annotations

import datetime as dt
import re

import polars as pl

from stockpredictor.quality import input_schemas as isch
from stockpredictor.validation.findings import ERROR, WARNING, Finding, examples_from


def _to_findings(table: str, failures: pl.DataFrame, severity: str) -> list[Finding]:
    if not failures.height:
        return []
    out = []
    for (check, column), g in failures.group_by(["check", "column"], maintain_order=True):
        label = f"{check}" + (f" en `{column}`" if column else "")
        out.append(
            Finding(
                "L1",
                "SCHEMA_" + re.sub(r"\(.*\)$", "", str(check)).upper(),
                severity,
                table,
                f"incumple {label}",
                count=g.height,
                examples=examples_from(g["failure_case"].cast(pl.String).to_list()),
                fix="Corrige los valores indicados en el CSV de origen y vuelve a ingerir.",
            )
        )
    return out


def check_schema(tables: dict[str, pl.DataFrame], as_of: dt.date) -> list[Finding]:
    out: list[Finding] = []
    for name, df in tables.items():
        errors, warns = isch.contract_failures(name, df, as_of)
        out += _to_findings(name, errors, ERROR) + _to_findings(name, warns, WARNING)
    return out
