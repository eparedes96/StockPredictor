"""L0: el paquete es el que dice su manifiesto (versiones, ficheros, hashes). Solo lee Parquet."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.intake.ingest import MANIFEST_FILE, compute_package_hash, sha256_file
from stockpredictor.quality import input_spec as sp
from stockpredictor.validation.findings import ERROR, WARNING, Finding


def _f(code: str, severity: str, message: str, fix: str = "", table: str = "(paquete)") -> Finding:
    return Finding("L0", code, severity, table, message, fix=fix)


def load_package(
    package_dir: Path, profile: str | None = None
) -> tuple[dict[str, Any] | None, dict[str, pl.DataFrame], dt.date | None, str, list[Finding]]:
    """Carga manifiesto y tablas. Devuelve (manifiesto, tablas, as_of, perfil, hallazgos L0)."""
    findings: list[Finding] = []
    path = package_dir / MANIFEST_FILE
    if not path.exists():
        return (
            None,
            {},
            None,
            profile or "P-TECH",
            [
                _f(
                    "PKG_MANIFEST_MISSING",
                    ERROR,
                    "no hay manifest.json",
                    "Genera el paquete con `stockpredictor ingest-input`.",
                )
            ],
        )
    try:
        m = json.loads(path.read_text(encoding="utf8"))
    except json.JSONDecodeError as e:
        return (
            None,
            {},
            None,
            profile or "P-TECH",
            [_f("PKG_MANIFEST_JSON", ERROR, f"manifest.json inválido ({e})")],
        )
    prof = profile or m.get("profile_requested") or "P-TECH"
    if prof not in sp.PROFILE_TABLES:
        findings.append(
            _f("PKG_PROFILE", ERROR, f"perfil desconocido {prof!r}", f"Válidos: {sp.PROFILES}")
        )
        prof = "P-TECH"
    if m.get("contract_version") != sp.INPUT_SCHEMA_VERSION:
        findings.append(
            _f(
                "PKG_CONTRACT_VERSION",
                ERROR,
                f"contract_version {m.get('contract_version')!r} != {sp.INPUT_SCHEMA_VERSION!r}",
                "Regenera el paquete con esta versión del sistema.",
            )
        )
    if "outputs" not in m or "package_hash" not in m:
        findings.append(
            _f(
                "PKG_NOT_INGESTED",
                ERROR,
                "el manifiesto no tiene outputs ni package_hash",
                "El validador solo lee paquetes producidos por `ingest-input`.",
            )
        )
        return m, {}, None, prof, findings
    try:
        as_of = dt.date.fromisoformat(str(m.get("as_of")))
    except ValueError:
        as_of = None
        findings.append(
            _f("PKG_AS_OF", ERROR, f"as_of {m.get('as_of')!r} no es una fecha AAAA-MM-DD")
        )
    tables: dict[str, pl.DataFrame] = {}
    outputs: dict[str, dict[str, Any]] = m["outputs"]
    for name, meta in sorted(outputs.items()):
        if name not in sp.TABLES:
            findings.append(
                _f("PKG_UNKNOWN_TABLE", WARNING, f"tabla {name!r} fuera del contrato", table=name)
            )
            continue
        f = package_dir / str(meta.get("file", f"{name}.parquet"))
        if not f.exists():
            findings.append(_f("PKG_FILE_MISSING", ERROR, f"falta el fichero {f.name}", table=name))
            continue
        if sha256_file(f) != meta.get("sha256"):
            findings.append(
                _f(
                    "PKG_HASH_MISMATCH",
                    ERROR,
                    f"{f.name} no coincide con el SHA-256 del manifiesto",
                    "El fichero se ha modificado después de la ingesta: vuelve a ingerir.",
                    table=name,
                )
            )
            continue
        df = pl.read_parquet(f)
        if df.height != meta.get("rows"):
            findings.append(
                _f(
                    "PKG_ROWS_MISMATCH",
                    ERROR,
                    f"{df.height} filas frente a {meta.get('rows')} declaradas",
                    table=name,
                )
            )
        tables[name] = df
    for extra in sorted(p.name for p in package_dir.glob("*.parquet")):
        if extra.removesuffix(".parquet") not in outputs:
            findings.append(
                _f("PKG_EXTRA_FILE", WARNING, f"{extra} no figura en el manifiesto", table=extra)
            )
    for name in sp.PROFILE_TABLES[prof]:
        if name not in outputs:
            findings.append(
                _f(
                    "PKG_TABLE_MISSING",
                    ERROR,
                    f"falta la tabla obligatoria del perfil {prof}",
                    f"Aporta `{name}` y vuelve a ingerir.",
                    table=name,
                )
            )
    if compute_package_hash(m, outputs) != m["package_hash"]:
        findings.append(
            _f(
                "PKG_PACKAGE_HASH",
                ERROR,
                "el package_hash no coincide con el contenido del manifiesto",
                "El manifiesto se ha editado a mano: vuelve a ingerir.",
            )
        )
    required = sp.PROVENANCE_REQUIRED + (sp.PROVENANCE_VAL_REQUIRED if prof == "P-VAL" else ())
    for key in required:
        if not isinstance(m.get("provenance"), dict) or m["provenance"].get(key) is None:
            findings.append(
                _f("PKG_PROVENANCE", ERROR, f"falta la declaración de procedencia `{key}`")
            )
    origin = (m.get("provenance") or {}).get("close_raw_origin_mix")
    if origin is not None and origin not in sp.CLOSE_RAW_ORIGINS:
        findings.append(
            _f(
                "PKG_PROVENANCE",
                ERROR,
                f"close_raw_origin_mix {origin!r} no es uno de {sp.CLOSE_RAW_ORIGINS}",
            )
        )
    return m, tables, as_of, prof, findings
