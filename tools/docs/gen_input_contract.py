"""Genera docs/contratos_entrada.md desde quality/input_spec.py (ADR 0062)."""

from __future__ import annotations

from pathlib import Path

from stockpredictor.quality import input_spec as sp

HAB = {
    "P-TECH": "modelos técnicos y baselines transversales",
    "P-FUND": "features de fundamentales",
    "P-VAL": "valoraciones (market cap, P/E, P/B…)",
}
LV = {"required": "obligatoria", "recommended": "recomendada", "optional": "opcional"}


def render() -> str:
    out = [
        f"# Contrato de entrada de datos (versión {sp.INPUT_SCHEMA_VERSION})\n",
        "Generado por `tools/docs/gen_input_contract.py` desde `src/stockpredictor/quality/"
        "input_spec.py` (única fuente de verdad); decisión en el ADR 0062. Umbrales en "
        "`configs/input_profiles.yaml`.\n",
        "El sistema **no extrae datos**: recibe un paquete por mercado, lo valida y solo entonces "
        "entrena o infiere. La carga manual de CSV o Parquet es el camino principal.\n",
        "## Perfiles\n",
        "| Perfil | Habilita | Tablas obligatorias |\n|---|---|---|",
    ]
    for p, t in sp.PROFILE_TABLES.items():
        out.append(f"| {p} | {HAB[p]} | {', '.join(t)} |")
    out.append(
        "\nLos perfiles son acumulativos. Hoy nadie cumple P-VAL: las valoraciones siguen "
        "apagadas (ADR 0013).\n"
    )
    for t in sp.TABLES.values():
        out.append(f"## `{t.name}` ({LV[t.level]}, desde {t.profile})\n{t.description}\n")
        out.append(f"Clave: `{', '.join(t.key)}`\n")
        out.append("| Columna | Tipo | Nivel | Descripción |\n|---|---|---|---|")
        for c in t.columns:
            d = c.description
            if c.derived_by_ingest:
                d += " *(la ingesta la completa si falta)*"
            if not c.nullable:
                d += " No admite vacíos."
            out.append(f"| `{c.name}` | {c.dtype} | {LV[c.level]} | {d} |")
        out.append("")
    req = ", ".join(f"`{x}`" for x in sp.MANIFEST_REQUIRED)
    prov = ", ".join(f"`{x}`" for x in sp.PROVENANCE_REQUIRED)
    out.append(
        f"""## Manifiesto (`manifest.json`)
Campos obligatorios: {req}.
Declaración de procedencia obligatoria: {prov}.

## Reglas de rechazo duro
- Dato real sin `available_at`.
- `available_at` anterior a `period_end` o posterior a `as_of`.
- Fecha inventada sin `is_test_data`.
- Ticker como identidad (se une siempre por `company_id`).

## Si falta la fecha real de publicación
Déjala vacía y declara una estimación conservadora con `available_at_estimated = true`. \
Nunca la inventes ni la copies de `period_end`.

## Etiquetas que acompañan a cualquier resultado
"con sesgo de supervivencia" (composición o precios de bajas incompletos), "fechas estimadas" \
(porcentaje) y "sin versiones point-in-time" (sin `first_release_value`).
"""
    )
    return "\n".join(out)


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / "docs" / "contratos_entrada.md"
    target.write_text(render(), encoding="utf8")
