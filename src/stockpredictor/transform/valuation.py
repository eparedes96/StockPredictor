"""Alineación point-in-time de acciones, cierre real y dividendos para valoraciones (ADR 0065).

Toda la lógica de fechas de las valoraciones vive aquí (CLAUDE.md, reglas 1 a 4); ``features/``
solo calcula razones fila a fila.

* **Acciones.** Una cifra de ``shares_outstanding`` vale desde la primera sesión *estrictamente
  posterior* a su ``available_at`` (como los fundamentales, ``fundamentals.effective_dates``). En
  cada fecha ``t`` se usa la última cifra ya conocida. La cifra está en la **base de splits de su
  ``as_of_date``** (o de su ``available_at`` si falta): para llevarla a ``t`` se multiplica por los
  splits con fecha ex en ``(as_of_date, t]``. **Nunca** se aplican splits posteriores a ``t``
  (look-ahead): un split futuro no cambia el recuento de una fecha pasada.
* **Obsolescencia.** Con más de ``max_staleness_days`` desde el ``available_at``, el recuento es
  ``NaN`` con estado ``shares_stale``; sin cifra conocida, ``no_shares``.
* **Cierre real.** ``close_raw`` se usa tal cual; si falta y se pide, ``reconstruct_close_raw`` lo
  reconstruye como ``close_split_adjusted`` × producto de los ratios de los splits con fecha ex
  posterior a esa sesión (invierte el ajuste del proveedor; es el cierre que se cotizó ese día, no
  información nueva). Queda marcado ``close_raw_origin = reconstructed``.
* **Dividendos.** Suma de importes con fecha ex en ``(t - ventana, t]``; los dividendos con fecha ex
  posterior a ``t`` no cuentan.

Los eventos pueden venir del contrato de entrada (``ratio``) o del interim (``split_ratio`` en texto
``"nuevas:antiguas"``). Solo polars y numpy; sin pandas. La usan entrenamiento e inferencia.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl
import yaml

from stockpredictor.quality.input_spec import CONFIG_DIR
from stockpredictor.transform import fundamentals as fu

ST_OK = "ok"
ST_NO_SHARES = "no_shares"
ST_SHARES_STALE = "shares_stale"
ORIGIN_OBSERVED = "observed"
ORIGIN_RECONSTRUCTED = "reconstructed"
SHARES_OUTPUT_COLUMNS = (
    "company_id",
    "date",
    "shares_asof",
    "shares_as_of_date",
    "shares_available_at",
    "shares_age_days",
    "shares_available_at_estimated",
    "shares_status",
)
_SHARES_REQUIRED = ("company_id", "available_at", "shares")


@dataclass(frozen=True)
class ValuationParams:
    """Parámetros de valoraciones; vienen de ``configs/valuation.yaml``."""

    max_staleness_days: int
    dividend_window_days: int
    allow_test_data: bool = False

    def __post_init__(self) -> None:
        if self.max_staleness_days <= 0 or self.dividend_window_days <= 0:
            raise ValueError("los plazos de valoración deben ser positivos")


def load_config(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    cfg: dict[str, Any] = yaml.safe_load((config_dir / "valuation.yaml").read_text(encoding="utf8"))
    if cfg.get("status") != "signed":
        raise ValueError("valuation.yaml no está firmado")
    return cfg


def load_params(allow_test_data: bool = False, config_dir: Path = CONFIG_DIR) -> ValuationParams:
    cfg = load_config(config_dir)
    return ValuationParams(
        max_staleness_days=int(cfg["shares"]["max_staleness_days"]),
        dividend_window_days=int(cfg["dividend"]["window_days"]),
        allow_test_data=allow_test_data,
    )


# --- Eventos ------------------------------------------------------------------------------------


def _parse_ratio(text: str | None) -> float | None:
    if not text or ":" not in text:
        return None
    a, b = text.split(":", 1)
    try:
        num, den = float(a), float(b)
    except ValueError:
        return None
    return num / den if den > 0 and num > 0 else None


def splits_table(events: pl.DataFrame | None) -> pl.DataFrame:
    """``company_id, ex_date, ratio`` (nuevas por antigua) de los splits; vacía si no hay."""
    empty = pl.DataFrame(schema={"company_id": pl.String, "ex_date": pl.Date, "ratio": pl.Float64})
    if events is None or events.height == 0:
        return empty
    sp = events.filter(pl.col("event_kind") == "split")
    if sp.height == 0:
        return empty
    if "ratio" in sp.columns:
        ratio = sp["ratio"].cast(pl.Float64)
    elif "split_ratio" in sp.columns:
        ratio = pl.Series([_parse_ratio(r) for r in sp["split_ratio"].to_list()], dtype=pl.Float64)
    else:
        raise ValueError("los eventos no traen ratio ni split_ratio")
    out = pl.DataFrame(
        {"company_id": sp["company_id"], "ex_date": sp["date"], "ratio": ratio}
    ).filter(pl.col("ratio").is_not_null() & (pl.col("ratio") > 0))
    return out.unique(["company_id", "ex_date"], keep="last").sort("company_id", "ex_date")


def dividends_table(events: pl.DataFrame | None) -> pl.DataFrame:
    """``company_id, ex_date, amount`` de los dividendos con importe; vacía si no hay."""
    empty = pl.DataFrame(schema={"company_id": pl.String, "ex_date": pl.Date, "amount": pl.Float64})
    if events is None or events.height == 0:
        return empty
    dv = events.filter(
        (pl.col("event_kind") == "dividend") & pl.col("amount").is_not_null()
    ).select("company_id", pl.col("date").alias("ex_date"), "amount")
    return (
        dv.group_by("company_id", "ex_date")
        .agg(pl.col("amount").sum())
        .sort("company_id", "ex_date")
    )


# --- Cierre real --------------------------------------------------------------------------------


def reconstruct_close_raw(prices: pl.DataFrame, events: pl.DataFrame | None) -> pl.DataFrame:
    """``company_id, date, close_raw, close_raw_origin`` reconstruido para las filas con
    ``close_split_adjusted``: ese cierre × producto de los ratios de los splits con ex posterior a
    la sesión (estricto: el día ex el precio ya está en la base nueva)."""
    need = {"company_id", "date", "close_split_adjusted"}
    if need - set(prices.columns):
        raise ValueError(
            f"faltan columnas para reconstruir close_raw: {sorted(need - set(prices.columns))}"
        )
    px = prices.filter(pl.col("close_split_adjusted").is_not_null()).select(
        "company_id", "date", "close_split_adjusted"
    )
    sp = splits_table(events)
    suffix = sp.with_columns(
        pl.col("ratio").reverse().cum_prod().reverse().over("company_id").alias("factor")
    ).select("company_id", "ex_date", "factor")
    j = px.sort("company_id", "date").join_asof(
        suffix.sort("company_id", "ex_date"),
        left_on="date",
        right_on="ex_date",
        by="company_id",
        strategy="forward",
        allow_exact_matches=False,
        check_sortedness=False,
    )
    return j.select(
        "company_id",
        "date",
        (pl.col("close_split_adjusted") * pl.col("factor").fill_null(1.0)).alias("close_raw"),
        pl.lit(ORIGIN_RECONSTRUCTED).alias("close_raw_origin"),
    )


def close_raw_with_origin(
    prices: pl.DataFrame, events: pl.DataFrame | None, reconstruct: bool = False
) -> pl.DataFrame:
    """``company_id, date, close_raw, close_raw_origin``: observado donde existe; reconstruido
    solo si se pide y donde falta. El origen observado respeta el declarado en el paquete."""
    has_origin = "close_raw_origin" in prices.columns
    obs = prices.filter(pl.col("close_raw").is_not_null()).select(
        "company_id",
        "date",
        "close_raw",
        (
            pl.col("close_raw_origin").fill_null(ORIGIN_OBSERVED)
            if has_origin
            else pl.lit(ORIGIN_OBSERVED)
        ).alias("close_raw_origin"),
    )
    if not reconstruct:
        return obs.sort("company_id", "date")
    rec = reconstruct_close_raw(prices, events)
    missing = rec.join(obs.select("company_id", "date"), on=["company_id", "date"], how="anti")
    return pl.concat([obs, missing]).sort("company_id", "date")


# --- Acciones -----------------------------------------------------------------------------------


def align_shares(
    shares: pl.DataFrame,
    keys: pl.DataFrame,
    sessions: list[dt.date],
    events: pl.DataFrame | None,
    params: ValuationParams,
) -> pl.DataFrame:
    """Acciones vigentes en cada ``(company_id, date)`` de ``keys`` (columnas
    ``SHARES_OUTPUT_COLUMNS``), una fila por clave y en el orden de ``keys``."""
    missing = [c for c in _SHARES_REQUIRED if c not in shares.columns]
    if missing:
        raise ValueError(f"faltan columnas en shares_outstanding: {missing}")
    if (
        not params.allow_test_data
        and "is_test_data" in shares.columns
        and bool(shares["is_test_data"].any())
    ):
        raise ValueError("shares_outstanding con datos de prueba: no entra en resultados reales")
    if keys.select("company_id", "date").is_duplicated().any():
        raise ValueError("claves duplicadas")
    k = keys.select("company_id", "date").with_row_index("_ord")
    sh = shares.select(
        "company_id",
        "available_at",
        "shares",
        (
            pl.col("as_of_date").fill_null(pl.col("available_at"))
            if "as_of_date" in shares.columns
            else pl.col("available_at")
        ).alias("as_of_date"),
        (
            pl.col("available_at_estimated").fill_null(False)
            if "available_at_estimated" in shares.columns
            else pl.lit(False)
        ).alias("available_at_estimated"),
    ).filter(pl.col("shares") > 0)
    eff = fu.effective_dates(sh["available_at"], sessions)
    sh = sh.with_columns(eff.alias("effective_date")).filter(pl.col("effective_date").is_not_null())
    j = k.sort("company_id", "date").join_asof(
        sh.sort("company_id", "effective_date"),
        left_on="date",
        right_on="effective_date",
        by="company_id",
        strategy="backward",
        check_sortedness=False,
    )
    # splits con ex en (as_of_date, t]
    sp = splits_table(events)
    if sp.height:
        adj = (
            j.select("_ord", "company_id", "date", "as_of_date")
            .filter(pl.col("as_of_date").is_not_null())
            .join(sp, on="company_id", how="inner")
            .filter(
                (pl.col("ex_date") > pl.col("as_of_date")) & (pl.col("ex_date") <= pl.col("date"))
            )
            .group_by("_ord")
            .agg(pl.col("ratio").product().alias("_factor"))
        )
        j = j.join(adj, on="_ord", how="left")
    else:
        j = j.with_columns(pl.lit(None, dtype=pl.Float64).alias("_factor"))
    age = (pl.col("date") - pl.col("available_at")).dt.total_days()
    known = pl.col("shares").is_not_null()
    fresh = known & (age <= params.max_staleness_days)
    out = j.with_columns(
        pl.when(fresh)
        .then(pl.col("shares") * pl.col("_factor").fill_null(1.0))
        .otherwise(None)
        .alias("shares_asof"),
        pl.when(known).then(pl.col("as_of_date")).otherwise(None).alias("shares_as_of_date"),
        pl.col("available_at").alias("shares_available_at"),
        pl.when(known).then(age).otherwise(None).cast(pl.Int64).alias("shares_age_days"),
        pl.col("available_at_estimated").alias("shares_available_at_estimated"),
        pl.when(~known)
        .then(pl.lit(ST_NO_SHARES))
        .when(~fresh)
        .then(pl.lit(ST_SHARES_STALE))
        .otherwise(pl.lit(ST_OK))
        .alias("shares_status"),
    )
    return out.sort("_ord").select(SHARES_OUTPUT_COLUMNS)


# --- Dividendos ---------------------------------------------------------------------------------


def dividends_ttm(
    events: pl.DataFrame | None, keys: pl.DataFrame, window_days: int
) -> pl.DataFrame:
    """``company_id, date, dividends_ttm``: suma de dividendos con ex en ``(t - ventana, t]``.

    Sin tabla de eventos (``None`` o vacía) el valor es nulo (no hay datos); con tabla, cero si la
    empresa no pagó en la ventana (no distingue «no pagó» de «el proveedor no lo tiene»)."""
    k = keys.select("company_id", "date")
    dv = dividends_table(events)
    if events is None or events.height == 0:
        return k.with_columns(pl.lit(None, dtype=pl.Float64).alias("dividends_ttm"))
    lo = pl.col("date") - pl.duration(days=window_days)
    agg = (
        k.join(dv, on="company_id", how="inner")
        .filter((pl.col("ex_date") <= pl.col("date")) & (pl.col("ex_date") > lo))
        .group_by("company_id", "date")
        .agg(pl.col("amount").sum().alias("dividends_ttm"))
    )
    return k.join(agg, on=["company_id", "date"], how="left").with_columns(
        pl.col("dividends_ttm").fill_null(0.0)
    )
