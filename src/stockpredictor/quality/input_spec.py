"""Especificación del paquete de entrada (ADR 0062): perfiles, tablas, columnas y umbrales.

Una sola fuente de verdad para plantillas, ingesta, validador y documentación. No valida datos:
declara qué se necesita. Los contratos pandera de cada tabla viven en ``quality/`` y se ajustan en
VI-2. Solo polars; sin red ni proveedores.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl
import yaml

INPUT_SCHEMA_VERSION = "1"
CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs"

PROFILES = ("P-TECH", "P-FUND", "P-VAL")  # acumulativos: cada uno incluye al anterior
USES = ("train", "infer")
REQUIRED, RECOMMENDED, OPTIONAL = "required", "recommended", "optional"
LEVELS = (REQUIRED, RECOMMENDED, OPTIONAL)
# Origen de cada umbral en configs/input_profiles.yaml.
ORIGINS = ("preregistered", "proposed_signed")


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    dtype: pl.DataType | type[pl.DataType]
    level: str  # obligatoria, recomendada u opcional
    description: str
    nullable: bool = True
    derived_by_ingest: bool = False  # el paso de ingesta la completa si el usuario no la trae


@dataclass(frozen=True)
class TableSpec:
    name: str
    level: str  # nivel de la tabla en su perfil
    profile: str  # perfil mínimo que la exige (si level == required)
    key: tuple[str, ...]
    description: str
    columns: tuple[ColumnSpec, ...]

    def required_columns(self) -> tuple[str, ...]:
        return tuple(
            c.name for c in self.columns if c.level == REQUIRED and not c.derived_by_ingest
        )


def _c(
    name: str,
    dtype: pl.DataType | type[pl.DataType],
    level: str,
    description: str,
    *,
    nullable: bool = True,
    derived: bool = False,
) -> ColumnSpec:
    return ColumnSpec(name, dtype, level, description, nullable, derived)


TABLES: dict[str, TableSpec] = {
    "index_membership": TableSpec(
        "index_membership",
        REQUIRED,
        "P-TECH",
        ("company_id", "index_id", "valid_from"),
        "Pertenencia al índice con altas y bajas, no solo los constituyentes actuales.",
        (
            _c(
                "company_id",
                pl.String,
                REQUIRED,
                "Identidad estable de la empresa, nunca el ticker",
                nullable=False,
            ),
            _c("index_id", pl.String, REQUIRED, "Identificador del índice", nullable=False),
            _c("valid_from", pl.Date, REQUIRED, "Primer día de pertenencia", nullable=False),
            _c("valid_to", pl.Date, REQUIRED, "Último día de pertenencia; vacío si sigue dentro"),
            _c("source", pl.String, REQUIRED, "De dónde sale el dato", nullable=False),
            _c("announcement_date", pl.Date, RECOMMENDED, "Fecha en que se hizo público el cambio"),
            _c("effective_date", pl.Date, RECOMMENDED, "Fecha efectiva del cambio"),
            _c(
                "is_reconstructed",
                pl.Boolean,
                RECOMMENDED,
                "Composición reconstruida con posterioridad",
            ),
            _c("confidence", pl.String, OPTIONAL, "high, medium o low"),
            _c(
                "is_test_data", pl.Boolean, REQUIRED, "Dato de prueba", nullable=False, derived=True
            ),
        ),
    ),
    "companies": TableSpec(
        "companies",
        REQUIRED,
        "P-TECH",
        ("company_id",),
        "Maestro de empresas: identidad, mercado, divisa y vida de la cotización.",
        (
            _c("company_id", pl.String, REQUIRED, "Identidad estable", nullable=False),
            _c("market_id", pl.String, REQUIRED, "Mercado de cotización", nullable=False),
            _c("currency", pl.String, REQUIRED, "Divisa de cotización (ISO 4217)", nullable=False),
            _c("isin", pl.String, RECOMMENDED, "ISIN"),
            _c("name", pl.String, RECOMMENDED, "Nombre"),
            _c("listing_date", pl.Date, RECOMMENDED, "Primera sesión cotizada"),
            _c("delisting_date", pl.Date, RECOMMENDED, "Última sesión cotizada; vacío si cotiza"),
            _c("delisting_reason", pl.String, RECOMMENDED, "merger, bankruptcy, delisted u otro"),
            _c(
                "is_financial",
                pl.Boolean,
                RECOMMENDED,
                "Banca o seguros (sus cifras no son comparables); obligatoria si hay fundamentales",
            ),
            _c("sector", pl.String, OPTIONAL, "Sector vigente"),
            _c("sector_valid_from", pl.Date, OPTIONAL, "Desde cuándo vale el sector"),
        ),
    ),
    "calendar": TableSpec(
        "calendar",
        RECOMMENDED,
        "P-TECH",
        ("market_id", "date"),
        "Sesiones del mercado, para contrastar huecos y barras fuera de sesión.",
        (
            _c("market_id", pl.String, REQUIRED, "Mercado", nullable=False),
            _c("date", pl.Date, REQUIRED, "Fecha", nullable=False),
            _c("is_session", pl.Boolean, REQUIRED, "Hubo sesión", nullable=False),
        ),
    ),
    "prices_daily": TableSpec(
        "prices_daily",
        REQUIRED,
        "P-TECH",
        ("company_id", "date"),
        "Precios diarios: adj_close o close_split_adjusted; close_raw solo si es real.",
        (
            _c("company_id", pl.String, REQUIRED, "Identidad estable", nullable=False),
            _c("date", pl.Date, REQUIRED, "Sesión", nullable=False),
            _c(
                "adj_close",
                pl.Float64,
                REQUIRED,
                "Cierre ajustado (retornos y técnicas); vacío si no hay",
            ),
            _c(
                "close_split_adjusted",
                pl.Float64,
                REQUIRED,
                "Cierre ajustado solo por splits; vacío si no hay",
            ),
            _c("volume", pl.Int64, REQUIRED, "Volumen en títulos"),
            _c("close_raw", pl.Float64, RECOMMENDED, "Cierre real sin ajustar y verificado"),
            _c(
                "close_raw_origin",
                pl.String,
                OPTIONAL,
                "observed (la fuente da el cierre real) o reconstructed (cierre ajustado por "
                "splits × splits posteriores); obligatoria si hay close_raw en P-VAL",
            ),
            _c("open", pl.Float64, RECOMMENDED, "Apertura"),
            _c("high", pl.Float64, RECOMMENDED, "Máximo"),
            _c("low", pl.Float64, RECOMMENDED, "Mínimo"),
            _c(
                "price_quality",
                pl.String,
                REQUIRED,
                "Se deduce de las columnas presentes",
                nullable=False,
                derived=True,
            ),
            _c("source", pl.String, REQUIRED, "Proveedor o 'manual'", nullable=False, derived=True),
            _c(
                "snapshot_id",
                pl.String,
                REQUIRED,
                "Identificador del paquete",
                nullable=False,
                derived=True,
            ),
            _c(
                "is_test_data", pl.Boolean, REQUIRED, "Dato de prueba", nullable=False, derived=True
            ),
        ),
    ),
    "price_adjustment_events": TableSpec(
        "price_adjustment_events",
        RECOMMENDED,
        "P-TECH",
        ("company_id", "date", "event_kind"),
        "Splits y dividendos con fecha ex; sin ellos no se explican los saltos de precio.",
        (
            _c("company_id", pl.String, REQUIRED, "Identidad estable", nullable=False),
            _c("date", pl.Date, REQUIRED, "Fecha ex", nullable=False),
            _c("event_kind", pl.String, REQUIRED, "split o dividend", nullable=False),
            _c("ratio", pl.Float64, RECOMMENDED, "Factor del split (nuevas por antigua)"),
            _c(
                "amount",
                pl.Float64,
                RECOMMENDED,
                "Importe del dividendo por acción, en la misma base de splits que "
                "close_split_adjusted",
            ),
        ),
    ),
    "fundamentals_reported": TableSpec(
        "fundamentals_reported",
        REQUIRED,
        "P-FUND",
        ("company_id", "scope", "period_end", "concept", "version"),
        "Cifras por empresa, periodo, concepto y versión, con su fecha de publicación.",
        (
            _c("company_id", pl.String, REQUIRED, "Identidad estable", nullable=False),
            _c("scope", pl.String, REQUIRED, "consolidated o individual", nullable=False),
            _c("period_end", pl.Date, REQUIRED, "Cierre del periodo", nullable=False),
            _c("period_type", pl.String, REQUIRED, "half_year o year", nullable=False),
            _c(
                "period_start",
                pl.Date,
                RECOMMENDED,
                "Primer día del periodo; si falta, se deriva de period_end y period_type",
            ),
            _c(
                "period_start_derived",
                pl.Boolean,
                REQUIRED,
                "True si period_start la calculó el sistema",
                nullable=False,
                derived=True,
            ),
            _c("concept", pl.String, REQUIRED, "Uno de los 11 conceptos canónicos", nullable=False),
            _c(
                "version",
                pl.Int64,
                REQUIRED,
                "0 = primera versión; 1.. = reexpresiones",
                nullable=False,
            ),
            _c(
                "value",
                pl.Float64,
                REQUIRED,
                "Importe en la divisa; vacío si value_status no es ok",
            ),
            _c(
                "value_status",
                pl.String,
                REQUIRED,
                "ok, not_applicable, not_reported o extraction_error",
                nullable=False,
            ),
            _c("currency", pl.String, REQUIRED, "Divisa", nullable=False),
            _c(
                "available_at",
                pl.Date,
                REQUIRED,
                "Fecha real de publicación de esta versión",
                nullable=False,
            ),
            _c(
                "available_at_estimated",
                pl.Boolean,
                REQUIRED,
                "True si la fecha no es la real",
                nullable=False,
            ),
            _c("first_release_value", pl.Float64, RECOMMENDED, "Valor de la primera versión"),
            _c("is_restated", pl.Boolean, RECOMMENDED, "La cifra es una reexpresión"),
            _c(
                "is_test_data", pl.Boolean, REQUIRED, "Dato de prueba", nullable=False, derived=True
            ),
        ),
    ),
    "shares_outstanding": TableSpec(
        "shares_outstanding",
        OPTIONAL,
        "P-VAL",
        ("company_id", "available_at"),
        "Acciones emitidas con su fecha de disponibilidad; solo para valoraciones y tamaño "
        "(ADR 0065).",
        (
            _c("company_id", pl.String, REQUIRED, "Identidad estable", nullable=False),
            _c(
                "available_at", pl.Date, REQUIRED, "Desde cuándo se conoce la cifra", nullable=False
            ),
            _c(
                "shares",
                pl.Float64,
                REQUIRED,
                "Acciones emitidas en la base de splits de as_of_date (no ajustadas a hoy)",
                nullable=False,
            ),
            _c(
                "as_of_date",
                pl.Date,
                RECOMMENDED,
                "Fecha a la que se refiere la cifra (p. ej. period_end); ≤ available_at. "
                "Si falta se usa available_at",
            ),
            _c(
                "shares_source",
                pl.String,
                RECOMMENDED,
                "capital_over_nominal, filing_cover, company_ir, corporate_action o third_party",
            ),
            _c("nominal_value", pl.Float64, RECOMMENDED, "Valor nominal usado (capital ÷ nominal)"),
            _c("capital_value", pl.Float64, RECOMMENDED, "Capital escriturado (capital ÷ nominal)"),
            _c(
                "available_at_estimated",
                pl.Boolean,
                RECOMMENDED,
                "True si available_at no es la fecha real de publicación",
            ),
            _c(
                "is_test_data", pl.Boolean, REQUIRED, "Dato de prueba", nullable=False, derived=True
            ),
        ),
    ),
    "index_level": TableSpec(
        "index_level",
        OPTIONAL,
        "P-TECH",
        ("index_id", "date", "return_type"),
        "Nivel del índice, solo diagnóstico y benchmark (no entra en el modelo).",
        (
            _c("index_id", pl.String, REQUIRED, "Índice", nullable=False),
            _c("date", pl.Date, REQUIRED, "Fecha", nullable=False),
            _c("level", pl.Float64, REQUIRED, "Nivel", nullable=False),
            _c("return_type", pl.String, REQUIRED, "price o total", nullable=False),
        ),
    ),
    "verification_points": TableSpec(
        "verification_points",
        OPTIONAL,
        "P-TECH",
        ("kind", "company_id", "date"),
        "Datos contrastados con una fuente independiente: cierres reales y fechas de publicación.",
        (
            _c(
                "kind",
                pl.String,
                REQUIRED,
                "close_raw, available_at, shares o market_cap",
                nullable=False,
            ),
            _c("company_id", pl.String, REQUIRED, "Identidad estable", nullable=False),
            _c(
                "date",
                pl.Date,
                REQUIRED,
                "Sesión (close_raw) o cierre del periodo (available_at)",
                nullable=False,
            ),
            _c(
                "value",
                pl.Float64,
                REQUIRED,
                "Valor contrastado (cierre real, acciones o capitalización; no en available_at)",
            ),
            _c(
                "date_value",
                pl.Date,
                REQUIRED,
                "Fecha de publicación contrastada (solo available_at)",
            ),
            _c("source", pl.String, REQUIRED, "Fuente independiente usada", nullable=False),
            _c(
                "source_ref",
                pl.String,
                RECOMMENDED,
                "URL o referencia del documento; obligatoria en shares y market_cap",
            ),
            _c(
                "source_independent_of",
                pl.String,
                RECOMMENDED,
                "Fuente del paquete de la que el punto es independiente (p. ej. yahoo)",
            ),
        ),
    ),
    "fx": TableSpec(
        "fx",
        OPTIONAL,
        "P-TECH",
        ("pair", "date"),
        "Tipos de cambio, solo diagnóstico en EUR (ADR 0012).",
        (
            _c("pair", pl.String, REQUIRED, "Par, p. ej. USDEUR", nullable=False),
            _c("date", pl.Date, REQUIRED, "Fecha", nullable=False),
            _c("rate", pl.Float64, REQUIRED, "Tasa", nullable=False),
        ),
    ),
}

# Tablas que exige cada perfil (acumulativo). fundamentals_filings no se pide: se deriva de
# available_at por informe dentro de fundamentals_reported.
PROFILE_TABLES: dict[str, tuple[str, ...]] = {
    "P-TECH": ("index_membership", "companies", "prices_daily"),
    "P-FUND": ("index_membership", "companies", "prices_daily", "fundamentals_reported"),
    "P-VAL": (
        "index_membership",
        "companies",
        "prices_daily",
        "fundamentals_reported",
        "shares_outstanding",
        "verification_points",
    ),
}

# Manifiesto: campos obligatorios y declaraciones de procedencia.
MANIFEST_REQUIRED = (
    "contract_version",
    "package_id",
    "as_of",
    "market_id",
    "index_id",
    "currency",
    "calendar_id",
    "tables",
)
PROVENANCE_REQUIRED = ("membership_reconstructed", "available_at_origin", "has_verified_close_raw")
# Declaraciones adicionales del perfil P-VAL (ADR 0065).
PROVENANCE_VAL_REQUIRED = ("close_raw_origin_mix", "shares_origin")
CLOSE_RAW_ORIGINS = ("observed", "reconstructed", "both", "none")


def load_thresholds(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    """Umbrales de ``configs/input_profiles.yaml`` como ``{nombre: valor}``."""
    raw = yaml.safe_load((config_dir / "input_profiles.yaml").read_text(encoding="utf8"))
    return {k: v["value"] for k, v in raw["thresholds"].items()}


def tables_for(profile: str) -> tuple[TableSpec, ...]:
    if profile not in PROFILE_TABLES:
        raise ValueError(f"perfil desconocido: {profile!r}; válidos: {PROFILES}")
    return tuple(TABLES[n] for n in PROFILE_TABLES[profile])
