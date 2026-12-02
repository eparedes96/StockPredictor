"""Ingesta de un paquete de entrada: CSV o Parquet a Parquet tipado, con manifiesto (ADR 0062).

Solo lee, tipa y completa las columnas derivadas; no juzga la calidad (eso es del validador, VI-2
en adelante). Nunca infiere tipos ni adivina formatos: lo ambiguo es un error con su corrección.
El resultado es determinista: mismo paquete, mismos bytes y mismo ``package_hash``.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.intake.issues import ERROR, WARNING, IntakeError, Issue, has_errors
from stockpredictor.quality import input_spec as sp

INGEST_VERSION = "1"
MANIFEST_FILE = "manifest.json"
REPORT_FILE = "ingest_report.md"
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EU_DATE = re.compile(r"^\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}$")
FLOAT = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")
COMMA_DECIMAL = re.compile(r"^[+-]?\d+,\d+$")
INT = re.compile(r"^[+-]?\d+$")
BOOL = {"true": True, "false": False, "1": True, "0": False}
PLACEHOLDER = "REEMPLAZAR"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _issue(code: str, file: str, message: str, fix: str, **kw: Any) -> Issue:
    return Issue(
        code=code, severity=kw.pop("severity", ERROR), file=file, message=message, fix=fix, **kw
    )


# ---------------------------------------------------------------- manifiesto
def read_manifest(input_dir: Path) -> tuple[dict[str, Any] | None, list[Issue]]:
    path = input_dir / "manifest.json"
    if not path.exists():
        return None, [
            _issue(
                "MANIFEST_MISSING",
                "manifest.json",
                "no existe",
                "Crea la plantilla con `stockpredictor init-input-template` y rellénala.",
            )
        ]
    try:
        m = json.loads(path.read_text(encoding="utf8"))
    except json.JSONDecodeError as e:
        return None, [
            _issue(
                "MANIFEST_JSON",
                "manifest.json",
                f"JSON inválido ({e})",
                "Revisa comas y comillas del fichero.",
            )
        ]
    issues: list[Issue] = []
    if not isinstance(m, dict):
        return None, [
            _issue("MANIFEST_JSON", "manifest.json", "debe ser un objeto JSON", "Usa la plantilla.")
        ]
    for key in sp.MANIFEST_REQUIRED:
        v = m.get(key)
        if v in (None, "", {}) or (isinstance(v, str) and v.startswith(PLACEHOLDER)):
            issues.append(
                _issue(
                    "MANIFEST_FIELD",
                    "manifest.json",
                    f"falta `{key}` o sigue sin rellenar",
                    f"Escribe un valor real en `{key}`.",
                    column=key,
                )
            )
    if m.get("contract_version") not in (None, sp.INPUT_SCHEMA_VERSION) and not any(
        i.column == "contract_version" for i in issues
    ):
        issues.append(
            _issue(
                "MANIFEST_VERSION",
                "manifest.json",
                f"contract_version {m['contract_version']!r} no soportada",
                f"Esta versión del sistema acepta {sp.INPUT_SCHEMA_VERSION!r}.",
                column="contract_version",
            )
        )
    as_of = m.get("as_of")
    if isinstance(as_of, str) and not as_of.startswith(PLACEHOLDER) and not ISO_DATE.match(as_of):
        issues.append(
            _issue(
                "MANIFEST_DATE",
                "manifest.json",
                f"`as_of` = {as_of!r} no es AAAA-MM-DD",
                "Escribe la fecha como 2026-12-01.",
                column="as_of",
            )
        )
    prov: dict[str, Any] = m["provenance"] if isinstance(m.get("provenance"), dict) else {}
    profile = str(m.get("profile") or m.get("profile_requested") or "")
    required = sp.PROVENANCE_REQUIRED + (sp.PROVENANCE_VAL_REQUIRED if profile == "P-VAL" else ())
    for key in required:
        v = prov.get(key)
        if v is None or (isinstance(v, str) and v.startswith(PLACEHOLDER)):
            issues.append(
                _issue(
                    "PROVENANCE_MISSING",
                    "manifest.json",
                    f"falta la declaración de procedencia `{key}`",
                    "Sin procedencia declarada no hay veredicto: respóndela con sinceridad.",
                    column=f"provenance.{key}",
                )
            )
    return m, issues


# ---------------------------------------------------------------- lectura de tablas
def find_files(input_dir: Path, table: str) -> list[Path]:
    files = [input_dir / f"{table}.csv", input_dir / f"{table}.parquet"]
    parts = sorted(input_dir.glob(f"{table}_part_*.csv")) + sorted(
        input_dir.glob(f"{table}_part_*.parquet")
    )
    return [f for f in files if f.exists()] + parts


def _suggest(name: str, valid: list[str]) -> str:
    close = difflib.get_close_matches(name, valid, n=1, cutoff=0.6)
    return f" ¿Querías decir `{close[0]}`?" if close else ""


def _cast_column(
    col: str, s: pl.Series, spec: sp.ColumnSpec, file: str, rows: pl.Series
) -> tuple[pl.Series, list[Issue]]:
    """Convierte una columna de texto (ya sin espacios; vacío = nulo) con reglas estrictas."""
    from stockpredictor.intake.templates import dtype_name

    kind = dtype_name(spec.dtype)
    issues: list[Issue] = []
    present = s.is_not_null()

    def bad(mask: pl.Series, code: str, msg: str, fix: str) -> None:
        idx = mask.arg_true().to_list()
        if idx:
            ex = [(int(rows[i]), str(s[i])) for i in idx[:5]]
            issues.append(_issue(code, file, msg, fix, column=col, count=len(idx), examples=ex))

    if kind == "String":
        return s, issues
    if kind == "Date":
        iso = s.str.contains(ISO_DATE.pattern).fill_null(True)
        eu = s.str.contains(EU_DATE.pattern).fill_null(False)
        bad(eu, "DATE_FORMAT", "fecha en formato local", "Escríbela como AAAA-MM-DD (2024-01-31).")
        bad(
            ~iso & ~eu,
            "DATE_INVALID",
            "no es una fecha AAAA-MM-DD",
            "Corrige el valor o déjalo vacío.",
        )
        parsed = s.str.to_date("%Y-%m-%d", strict=False)
        bad(
            present & iso & parsed.is_null(),
            "DATE_INVALID",
            "fecha que no existe en el calendario",
            "Revisa día y mes.",
        )
        return parsed, issues
    if kind in ("Float64", "Int64"):
        pat = FLOAT.pattern if kind == "Float64" else INT.pattern
        ok = s.str.contains(pat).fill_null(True)
        comma = s.str.contains(COMMA_DECIMAL.pattern).fill_null(False)
        bad(
            comma,
            "DECIMAL_COMMA",
            "decimal con coma",
            "Usa punto decimal (10.5) y sin separador de miles.",
        )
        what = "número" if kind == "Float64" else "entero"
        bad(
            ~ok & ~comma,
            "NUMBER_INVALID",
            f"no es un {what}",
            "Quita textos, símbolos y separadores de miles; deja vacío si no hay dato.",
        )
        num = s.str.replace_all(r"^\+", "").cast(pl.Float64, strict=False)
        bad(present & ok & num.is_null(), "NUMBER_INVALID", f"no es un {what}", "Corrige el valor.")
        bad(
            present & ok & ~num.is_finite().fill_null(True),
            "NUMBER_INVALID",
            "valor no finito",
            "Quítalo.",
        )
        if kind == "Float64":
            return num, issues
        frac = num != num.round(0)
        bad(
            present & frac.fill_null(False),
            "NUMBER_INVALID",
            "no es un entero",
            "Redondea el valor.",
        )
        return num.cast(pl.Int64, strict=False), issues
    if kind == "Boolean":
        low = s.str.to_lowercase()
        valid = low.is_in(list(BOOL)).fill_null(True)
        bad(~valid, "BOOL_INVALID", "no es true/false", "Escribe true o false (1 o 0).")
        return low.replace_strict(BOOL, default=None, return_dtype=pl.Boolean), issues
    raise AssertionError(kind)


def read_table_file(
    path: Path, table: sp.TableSpec, delimiter: str
) -> tuple[pl.DataFrame | None, list[Issue]]:
    """Lee un fichero de una tabla y lo devuelve con tipos finales, o ``None`` si hay errores."""
    name = path.name
    issues: list[Issue] = []
    spec_cols = {c.name: c for c in table.columns if not c.derived_by_ingest}
    derived = {c.name for c in table.columns if c.derived_by_ingest}
    try:
        if path.suffix == ".parquet":
            raw = pl.read_parquet(path)
            raw = raw.with_columns(
                [
                    pl.col(c).cast(pl.String) if raw[c].dtype != pl.String else pl.col(c)
                    for c in raw.columns
                ]
            )
            # Parquet ya es tipado: se reconvierte desde texto con las mismas reglas estrictas.
            raw = raw.with_columns([pl.col(c).replace("", None) for c in raw.columns])
        else:
            head = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:1]
            if head and delimiter == "," and ";" in head[0] and "," not in head[0]:
                return None, [
                    _issue(
                        "DELIMITER",
                        name,
                        "el separador parece `;`",
                        "Vuelve a ejecutar con `--delimiter ';'`.",
                    )
                ]
            raw = pl.read_csv(
                path, separator=delimiter, infer_schema=False, encoding="utf8", has_header=True
            )
    except (pl.exceptions.PolarsError, UnicodeDecodeError, OSError) as e:
        return None, [
            _issue(
                "FILE_READ",
                name,
                f"no se puede leer ({e})",
                "Guárdalo como CSV UTF-8 o Parquet. Una fila con más o menos campos que la "
                "cabecera suele ser un decimal con coma sin comillas o una coma en un texto.",
            )
        ]
    raw = raw.rename({c: c.lstrip("﻿").strip() for c in raw.columns})
    cols = list(raw.columns)
    # columnas de más / de menos
    for c in cols:
        if c in derived:
            issues.append(
                _issue(
                    "COLUMN_DERIVED",
                    name,
                    f"`{c}` la completa el sistema",
                    f"Borra la columna `{c}`.",
                    column=c,
                    severity=WARNING,
                )
            )
        elif c not in spec_cols:
            issues.append(
                _issue(
                    "COLUMN_UNKNOWN",
                    name,
                    f"columna `{c}` desconocida",
                    "Borra la columna o corrige el nombre." + _suggest(c, list(spec_cols)),
                    column=c,
                )
            )
    for c, cs in spec_cols.items():
        if cs.level == sp.REQUIRED and c not in cols:
            issues.append(
                _issue(
                    "COLUMN_MISSING",
                    name,
                    f"falta la columna obligatoria `{c}`",
                    f"Añade `{c}` ({cs.description}).",
                    column=c,
                )
            )
    if has_errors(issues):
        return None, issues
    raw = raw.with_columns(
        [pl.col(c).str.strip_chars().replace("", None) for c in cols if raw[c].dtype == pl.String]
    ).drop([c for c in cols if c in derived])
    rows = pl.Series("row", range(2, raw.height + 2))  # fila del fichero (1 = cabecera)
    out: dict[str, pl.Series] = {}
    for c in raw.columns:
        cs = spec_cols[c]
        casted, iss = _cast_column(c, raw[c], cs, name, rows)
        issues += iss
        if not cs.nullable:
            nulls = casted.is_null().arg_true().to_list()
            if nulls:
                ex = [(int(rows[i]), "(vacío)") for i in nulls[:5]]
                code = "AVAILABLE_AT_MISSING" if c == "available_at" else "NULL_NOT_ALLOWED"
                fix = (
                    "Dato real sin fecha de publicación: se rechaza. Pon la fecha real o una "
                    "estimación conservadora con available_at_estimated = true."
                    if c == "available_at"
                    else f"`{c}` no admite vacíos: rellénalo o elimina la fila."
                )
                issues.append(
                    _issue(code, name, f"`{c}` vacío", fix, column=c, count=len(nulls), examples=ex)
                )
        out[c] = casted
    if has_errors(issues):
        return None, issues
    df = pl.DataFrame(out)
    # columnas opcionales o recomendadas ausentes: nulas con su tipo
    for c, cs in spec_cols.items():
        if c not in df.columns:
            df = df.with_columns(pl.lit(None, dtype=cs.dtype).alias(c))
    return df.select(list(spec_cols)), issues


def derive_price_columns(df: pl.DataFrame, manifest: dict[str, Any], table: str) -> pl.DataFrame:
    """Completa ``price_quality``, ``source``, ``snapshot_id`` e ``is_test_data`` de precios."""
    verified = bool(manifest.get("provenance", {}).get("has_verified_close_raw"))
    adj, spl, raw = pl.col("adj_close"), pl.col("close_split_adjusted"), pl.col("close_raw")
    quality = (
        pl.when(verified & raw.is_not_null() & adj.is_not_null())
        .then(pl.lit("raw_verified"))
        .when(adj.is_not_null() & spl.is_not_null())
        .then(pl.lit("adj_only"))
        .when(adj.is_null() & spl.is_not_null())
        .then(pl.lit("split_only"))
        .when(adj.is_null() & spl.is_null() & raw.is_not_null())
        .then(pl.lit("close_only"))
        .otherwise(pl.lit("adj_only"))
    )
    provider = str(manifest.get("tables", {}).get(table, {}).get("provider", "manual"))
    return df.with_columns(
        quality.alias("price_quality"),
        pl.lit(provider).alias("source"),
        pl.lit(str(manifest["package_id"])).alias("snapshot_id"),
        pl.lit(bool(manifest.get("is_test_data", False))).alias("is_test_data"),
    )


def derive_test_flag(df: pl.DataFrame, manifest: dict[str, Any]) -> pl.DataFrame:
    if "is_test_data" in df.columns:
        return df
    return df.with_columns(pl.lit(bool(manifest.get("is_test_data", False))).alias("is_test_data"))


def derive_period_start(df: pl.DataFrame) -> pl.DataFrame:
    """Completa ``period_start`` desde ``period_end`` y ``period_type`` y marca cuáles derivó.

    ``half_year`` = 6 meses y ``year`` = 12, contados hasta ``period_end`` incluido: el día
    siguiente al cierre menos 6 o 12 meses. Si se aporta, no se toca."""
    if "period_start" not in df.columns:
        df = df.with_columns(pl.lit(None, dtype=pl.Date).alias("period_start"))
    nxt = pl.col("period_end") + pl.duration(days=1)
    derived = (
        pl.when(pl.col("period_type") == "half_year")
        .then(nxt.dt.offset_by("-6mo"))
        .when(pl.col("period_type") == "year")
        .then(nxt.dt.offset_by("-12mo"))
    )
    missing = pl.col("period_start").is_null()
    return df.with_columns(
        pl.when(missing).then(derived).otherwise(pl.col("period_start")).alias("period_start"),
        missing.alias("period_start_derived"),
    )


def complete_optional_columns(df: pl.DataFrame, table: str) -> pl.DataFrame:
    """Añade, nulas y tipadas, las columnas no obligatorias que falten (paquetes de otra época)."""
    spec = sp.TABLES[table]
    add = [
        pl.lit(None, dtype=c.dtype).alias(c.name)
        for c in spec.columns
        if c.name not in df.columns and c.level != sp.REQUIRED
    ]
    return df.with_columns(add) if add else df


# ---------------------------------------------------------------- orquestación
CANONICAL_EXTRA_KEYS = (
    "profile",
    "profile_requested",
    "ingest_version",
    "inputs",
    "outputs",
    "package_hash",
)


def compute_package_hash(manifest: dict[str, Any], outputs: dict[str, dict[str, Any]]) -> str:
    """Hash del paquete: manifiesto del usuario (sin campos de ingesta) y huellas de las tablas."""
    core = {k: manifest[k] for k in sorted(manifest) if k not in CANONICAL_EXTRA_KEYS}
    payload = {"manifest": core, "outputs": outputs, "ingest": INGEST_VERSION}
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def write_package(
    out_dir: Path,
    manifest: dict[str, Any],
    tables: dict[str, pl.DataFrame],
    profile: str,
    inputs: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Escribe un paquete canónico (Parquet + manifiesto con hashes). También lo usa la conversión
    de datos ya existentes a paquete."""
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, dict[str, Any]] = {}
    for tname, df in sorted(tables.items()):
        if tname == "prices_daily" and "price_quality" not in df.columns:
            df = derive_price_columns(df, manifest, tname)
        elif tname in ("index_membership", "fundamentals_reported", "shares_outstanding"):
            df = derive_test_flag(df, manifest)
        df = complete_optional_columns(df, tname)
        if tname == "fundamentals_reported":
            df = derive_period_start(df)
        df = df.sort([c for c in sp.TABLES[tname].key if c in df.columns])
        path = out_dir / f"{tname}.parquet"
        df.write_parquet(path, compression="zstd", statistics=False)
        outputs[tname] = {"file": path.name, "sha256": sha256_file(path), "rows": df.height}
    package_hash = compute_package_hash(manifest, outputs)
    canonical = {
        **{k: v for k, v in manifest.items() if k not in CANONICAL_EXTRA_KEYS},
        "profile_requested": profile,
        "ingest_version": INGEST_VERSION,
        "inputs": inputs or {},
        "outputs": outputs,
        "package_hash": package_hash,
    }
    (out_dir / MANIFEST_FILE).write_text(
        json.dumps(canonical, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n",
        encoding="utf8",
    )
    return {"package_hash": package_hash, "outputs": outputs}


def ingest_package(
    input_dir: Path, out_dir: Path, profile: str, delimiter: str = ","
) -> dict[str, Any]:
    """Ingiere el paquete. Escribe el informe siempre y las tablas solo si no hay errores."""
    if profile not in sp.PROFILE_TABLES:
        raise ValueError(f"perfil desconocido: {profile!r}; válidos: {sp.PROFILES}")
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest, issues = read_manifest(input_dir)
    tables: dict[str, pl.DataFrame] = {}
    inputs: dict[str, list[dict[str, Any]]] = {}
    if manifest is not None:
        declared: dict[str, Any] = (
            manifest["tables"] if isinstance(manifest.get("tables"), dict) else {}
        )
        for tname, tspec in sp.TABLES.items():
            files = find_files(input_dir, tname)
            needed = tname in sp.PROFILE_TABLES[profile]
            if not files:
                if needed:
                    issues.append(
                        _issue(
                            "TABLE_MISSING",
                            f"{tname}.csv",
                            f"falta la tabla obligatoria del perfil {profile}",
                            f"Crea `{tname}.csv` (o partes `{tname}_part_01.csv`).",
                        )
                    )
                continue
            if (
                tname not in declared
                or not isinstance(declared[tname], dict)
                or not declared[tname].get("provider")
                or str(declared[tname].get("provider", "")).startswith(PLACEHOLDER)
            ):
                issues.append(
                    _issue(
                        "TABLE_UNDECLARED",
                        "manifest.json",
                        f"`tables.{tname}` sin proveedor declarado",
                        "Añade proveedor y `downloaded_at` de esa tabla en el manifiesto.",
                        column=tname,
                    )
                )
                continue
            frames = []
            for f in files:
                df, iss = read_table_file(f, tspec, delimiter)
                issues += iss
                if df is not None:
                    frames.append(df)
                    inputs.setdefault(tname, []).append(
                        {"file": f.name, "sha256": sha256_file(f), "rows": df.height}
                    )
            if len(frames) == len(files):
                tables[tname] = pl.concat(frames, how="vertical")
    ok = manifest is not None and not has_errors(issues)
    result: dict[str, Any] = {"ok": ok, "issues": issues, "profile": profile}
    if ok:
        assert manifest is not None
        written = write_package(out_dir, manifest, tables, profile, inputs)
        result.update(package_hash=written["package_hash"], outputs=written["outputs"])
    (out_dir / REPORT_FILE).write_text(render_report(result, manifest), encoding="utf8")
    return result


def render_report(result: dict[str, Any], manifest: dict[str, Any] | None) -> str:
    issues: list[Issue] = result["issues"]
    errors = [i for i in issues if i.severity == ERROR]
    warns = [i for i in issues if i.severity == WARNING]
    lines = [
        "# Informe de ingesta",
        "",
        f"Perfil solicitado: `{result['profile']}`. Versión de ingesta `{INGEST_VERSION}`.",
        "Resultado: "
        + ("**correcto**" if result["ok"] else f"**rechazado** ({len(errors)} error(es))"),
        "",
        "La ingesta solo tipa y completa columnas; la aptitud la decide el validador.",
        "",
    ]
    if result["ok"]:
        lines += [
            f"Hash del paquete: `{result['package_hash']}`",
            "",
            "| Tabla | Filas |",
            "|---|---|",
        ]
        lines += [f"| {t} | {o['rows']} |" for t, o in result["outputs"].items()]
        lines.append("")
    if errors:
        lines += ["## Errores", ""] + [i.render() for i in errors] + [""]
    if warns:
        lines += ["## Avisos", ""] + [i.render() for i in warns] + [""]
    if manifest is None and not issues:
        lines.append("Sin manifiesto.")
    return "\n".join(lines) + "\n"


def raise_if_errors(result: dict[str, Any]) -> None:
    if not result["ok"]:
        raise IntakeError(result["issues"])
