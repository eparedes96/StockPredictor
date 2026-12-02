"""Plantillas CSV, guía y ``schema.json`` para preparar un paquete a mano (ADR 0062)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.quality import input_spec as sp

LEVEL_ES = {"required": "obligatoria", "recommended": "recomendada", "optional": "opcional"}
FORMAT_ES = {
    "String": "texto",
    "Date": "fecha AAAA-MM-DD",
    "Float64": "número con punto decimal, sin separador de miles",
    "Int64": "entero",
    "Boolean": "true o false",
}
EXAMPLES: dict[str, str] = {
    "company_id": "es_ejemplo",
    "index_id": "ibex35",
    "market_id": "XMAD",
    "currency": "EUR",
    "source": "manual",
    "value_status": "ok",
    "scope": "consolidated",
    "period_type": "year",
    "concept": "revenue",
    "event_kind": "dividend",
    "return_type": "price",
    "pair": "USDEUR",
}
DTYPE_EXAMPLES = {
    "String": "texto",
    "Date": "2024-01-31",
    "Float64": "10.5",
    "Int64": "1000",
    "Boolean": "false",
}


def dtype_name(dtype: pl.DataType | type[pl.DataType]) -> str:
    return str(dtype).split("(")[0]


def user_columns(table: sp.TableSpec) -> list[sp.ColumnSpec]:
    """Columnas que el usuario puede aportar (las derivadas las completa la ingesta)."""
    return [c for c in table.columns if not c.derived_by_ingest]


def example_row(table: sp.TableSpec) -> list[str]:
    return [EXAMPLES.get(c.name, DTYPE_EXAMPLES[dtype_name(c.dtype)]) for c in user_columns(table)]


def template_tables(profile: str, with_optional: bool) -> list[sp.TableSpec]:
    needed = set(sp.PROFILE_TABLES[profile])
    out = []
    for t in sp.TABLES.values():
        if (
            t.name in needed
            or t.level == sp.RECOMMENDED
            or (with_optional and t.level == sp.OPTIONAL)
        ):
            out.append(t)
    return out


def schema_json(profile: str, with_optional: bool = False) -> dict[str, Any]:
    tables = {}
    for t in template_tables(profile, with_optional):
        tables[t.name] = {
            "level": "required" if t.name in sp.PROFILE_TABLES[profile] else t.level,
            "key": list(t.key),
            "columns": [
                {
                    "name": c.name,
                    "type": dtype_name(c.dtype),
                    "level": c.level,
                    "nullable": c.nullable,
                    "description": c.description,
                }
                for c in user_columns(t)
            ],
        }
    return {"contract_version": sp.INPUT_SCHEMA_VERSION, "profile": profile, "tables": tables}


def manifest_template(profile: str) -> dict[str, Any]:
    return {
        "contract_version": sp.INPUT_SCHEMA_VERSION,
        "package_id": "REEMPLAZAR: nombre corto y único, p. ej. ibex35_2026-12-01",
        "as_of": "REEMPLAZAR: AAAA-MM-DD, fecha hasta la que llegan los datos",
        "market_id": "REEMPLAZAR: p. ej. XMAD",
        "index_id": "REEMPLAZAR: p. ej. ibex35",
        "currency": "REEMPLAZAR: divisa de cotización, p. ej. EUR",
        "calendar_id": "REEMPLAZAR: calendario de sesiones, p. ej. XMAD",
        "is_test_data": False,
        "profile": profile,
        "tables": {
            t: {"provider": "REEMPLAZAR: proveedor o 'manual'", "downloaded_at": "AAAA-MM-DD"}
            for t in sp.PROFILE_TABLES[profile]
        },
        "provenance": {
            "membership_reconstructed": "REEMPLAZAR: true si la composición se reconstruyó después",
            "available_at_origin": "REEMPLAZAR: source (fecha real), estimated o mixed",
            "has_verified_close_raw": "REEMPLAZAR: true solo si close_raw es real y verificado",
            **(
                {
                    "close_raw_origin_mix": "REEMPLAZAR: observed, reconstructed, both o none",
                    "shares_origin": "REEMPLAZAR: capital_over_nominal, manual, filing_cover...",
                }
                if profile == "P-VAL"
                else {}
            ),
        },
    }


def render_guide(profile: str, with_optional: bool) -> str:
    lines = [
        f"# Cómo preparar el paquete de entrada (perfil {profile})",
        "",
        "1. Rellena `manifest.json` (sustituye todo lo que empiece por `REEMPLAZAR`).",
        "2. Rellena un CSV por tabla. Las cabeceras ya están; no cambies los nombres.",
        "3. Una tabla grande puede ir por partes: `prices_daily_part_01.csv`, `..._part_02.csv`.",
        "4. Ejecuta `stockpredictor ingest-input --input <esta carpeta> --out <salida>`.",
        "   Si hay errores, el informe dice fichero, fila, columna, valor visto y cómo corregirlo.",
        "",
        "## Formato",
        "- Codificación UTF-8, separador coma (si tu Excel usa `;`, pasa `--delimiter ';'`).",
        "- Fechas `AAAA-MM-DD` (nunca `31/01/2024`).",
        "- Números con punto decimal (`10.5`, no `10,5`) y sin separador de miles.",
        "- Booleanos `true` o `false`. Celda vacía = dato ausente (no escribas 0 ni `N/A`).",
        "- Identifica la empresa siempre con `company_id` estable, nunca con el ticker.",
        "",
        "## Reglas que no se negocian",
        "- Un dato real sin `available_at` se rechaza. Si no conoces la fecha real, estímala",
        "  de forma conservadora, pon `available_at_estimated = true` y dilo en `provenance`.",
        "  No la inventes.",
        "- `available_at` no puede ser anterior a `period_end` ni posterior a `as_of`.",
        "- Incluye las empresas que salieron del índice, con sus precios si los tienes.",
        "- `close_raw` solo si es el cierre real sin ajustar y lo has contrastado con otra fuente.",
        "",
    ]
    for t in template_tables(profile, with_optional):
        lines += [
            f"## `{t.name}`",
            t.description,
            "",
            f"Clave: `{', '.join(t.key)}`",
            "",
            "| Columna | Formato | Nivel | Descripción |",
            "|---|---|---|---|",
        ]
        for c in user_columns(t):
            fmt = FORMAT_ES[dtype_name(c.dtype)]
            nulls = "" if c.nullable else " No admite vacíos."
            lines.append(f"| `{c.name}` | {fmt} | {LEVEL_ES[c.level]} | {c.description}.{nulls} |")
        lines += ["", "Ejemplo de fila: `" + ",".join(example_row(t)) + "`", ""]
    return "\n".join(lines)


def write_template(out_dir: Path, profile: str, with_optional: bool = False) -> list[Path]:
    """Crea la carpeta de plantilla; no sobrescribe nada que ya exista."""
    if profile not in sp.PROFILE_TABLES:
        raise ValueError(f"perfil desconocido: {profile!r}; válidos: {sp.PROFILES}")
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {
        "manifest.json": json.dumps(manifest_template(profile), indent=2, ensure_ascii=False)
        + "\n",
        "schema.json": json.dumps(schema_json(profile, with_optional), indent=2, ensure_ascii=False)
        + "\n",
        "LEEME.md": render_guide(profile, with_optional),
    }
    for t in template_tables(profile, with_optional):
        files[f"{t.name}.csv"] = ",".join(c.name for c in user_columns(t)) + "\n"
    existing = [n for n in files if (out_dir / n).exists()]
    if existing:
        raise FileExistsError(f"ya existen en {out_dir}: {', '.join(existing)}")
    written = []
    for name, text in files.items():
        path = out_dir / name
        path.write_text(text, encoding="utf8")
        written.append(path)
    return written
