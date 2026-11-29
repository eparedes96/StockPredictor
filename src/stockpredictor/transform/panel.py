"""Esqueleto del panel point-in-time (CV-2, ADR 0040): sesiones x empresa x pertenencia al índice.

Reglas (ADR 0005, 0026, 0029 y ``CLAUDE.md``):

* El calendario de sesiones es la unión de las fechas con precio de al menos una empresa. Una
  sesión sin precio de una empresa queda explícita (``has_price_t = False``): no se rellena.
* Entrada al cierre de la sesión siguiente a ``t``; salida en la última sesión
  ``<= entrada + N`` días naturales (N en días naturales). Si ``entrada + N`` supera la última
  sesión conocida, la etiqueta no ha madurado (``label_available = False``).
* Pertenencia: ``valid_from <= t < valid_to`` (``valid_to`` nulo = vigente), con ``company_id``.

Solo polars y numpy; sin pandas. Lo usan entrenamiento e inferencia (un solo código).
"""

from __future__ import annotations

import numpy as np
import polars as pl

FREQUENCIES = {"weekly", "monthly"}


def sessions_table(prices: pl.DataFrame) -> pl.DataFrame:
    """Calendario de sesiones: fechas con precio de al menos una empresa. ``si`` es su índice."""
    return (
        prices.select("date")
        .unique()
        .sort("date")
        .with_row_index("si")
        .with_columns(pl.col("si").cast(pl.Int64))
    )


def horizon_calendar(
    sessions: pl.DataFrame, horizon_days: int, keep_immature: bool = False
) -> pl.DataFrame:
    """Por sesión ``t``: sesión de entrada (t+1) y de salida (última <= entrada + N días).

    Con ``keep_immature`` devuelve todas las sesiones; las que no han madurado (incluida la última,
    sin sesión de entrada) traen ``entry_si``, ``exit_si``, ``entry_date`` y ``label_end_date``
    nulos y ``label_available = False``.
    """
    days = sessions["date"].cast(pl.Int32).to_numpy()
    dates = sessions["date"].to_numpy()
    n = len(days)
    if n < 2:
        raise ValueError("hacen falta al menos dos sesiones")
    si_all = np.arange(n)
    entry = np.minimum(si_all + 1, n - 1)
    target = days[entry] + horizon_days
    mature = (si_all < n - 1) & (target <= days[-1])
    exit_si = np.searchsorted(days, target, side="right") - 1
    entry_arr = np.where(mature, entry, -1)
    exit_arr = np.where(mature, exit_si, -1)
    out = pl.DataFrame(
        {
            "si": si_all,
            "entry_si": entry_arr,
            "exit_si": exit_arr,
            "entry_date": dates[np.where(mature, entry, 0)],
            "label_end_date": dates[np.where(mature, exit_si, 0)],
            "label_available": mature,
        },
        schema_overrides={"si": pl.Int64, "entry_si": pl.Int64, "exit_si": pl.Int64},
    )
    if not keep_immature:
        return out.filter(pl.col("label_available")).drop("label_available")
    null_if = pl.when(pl.col("label_available"))
    return out.with_columns(
        null_if.then(pl.col("entry_si")).alias("entry_si"),
        null_if.then(pl.col("exit_si")).alias("exit_si"),
        null_if.then(pl.col("entry_date")).alias("entry_date"),
        null_if.then(pl.col("label_end_date")).alias("label_end_date"),
    )


def decision_dates(sessions: pl.DataFrame, frequency: str) -> pl.DataFrame:
    """Última sesión de cada semana ISO (``weekly``) o de cada mes (``monthly``)."""
    if frequency not in FREQUENCIES:
        raise ValueError(f"frecuencia desconocida: {frequency}")
    if frequency == "weekly":
        keys = [pl.col("date").dt.iso_year().alias("k1"), pl.col("date").dt.week().alias("k2")]
    else:
        keys = [pl.col("date").dt.year().alias("k1"), pl.col("date").dt.month().alias("k2")]
    return (
        sessions.with_columns(keys)
        .group_by("k1", "k2")
        .agg(pl.col("si").max(), pl.col("date").max())
        .sort("si")
        .select("si", "date")
    )


def membership_flag(dates: pl.DataFrame, intervals: pl.DataFrame) -> pl.DataFrame:
    """``si, date, company_id, in_universe`` para cada fecha x empresa con algún intervalo.

    ``intervals`` trae ``company_id, valid_from, valid_to`` (``valid_to`` nulo = vigente). Una
    empresa con varios intervalos que se solapan cuenta una sola vez por fecha.
    """
    companies = intervals.select("company_id").unique().sort("company_id")
    grid = dates.select("si", "date").join(companies, how="cross")
    inside = (
        dates.select("si", "date")
        .join(intervals.select("company_id", "valid_from", "valid_to"), how="cross")
        .filter(
            (pl.col("valid_from") <= pl.col("date"))
            & (pl.col("valid_to").is_null() | (pl.col("date") < pl.col("valid_to")))
        )
        .select("si", "company_id")
        .unique()
        .with_columns(pl.lit(True).alias("in_universe"))
    )
    return (
        grid.join(inside, on=["si", "company_id"], how="left")
        .with_columns(pl.col("in_universe").fill_null(False))
        .sort("date", "company_id")
    )


def build_skeleton(
    sessions: pl.DataFrame,
    intervals: pl.DataFrame,
    horizon_days: int,
    frequency: str | None,
    eligible: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Esqueleto (fecha de decisión x empresa) con el calendario del horizonte y ``in_universe``.

    ``frequency`` = ``None`` usa todas las sesiones como fechas de decisión (inferencia y pruebas).
    ``eligible`` (opcional, ``company_id, date``) restringe ``in_universe`` a las parejas con filtro
    point-in-time (p. ej. liquidez). Incluye las fechas sin madurar con ``label_available = False``.
    Columnas: ``date, si, entry_si, exit_si, entry_date, label_end_date, label_available,
    company_id, in_universe``.
    """
    cal = horizon_calendar(sessions, horizon_days, keep_immature=True)
    dec = sessions if frequency is None else decision_dates(sessions, frequency)
    dec = dec.select("si", "date").join(cal, on="si", how="inner")
    flags = membership_flag(dec.select("si", "date"), intervals)
    if eligible is not None:
        ok = eligible.select("company_id", "date").unique().with_columns(pl.lit(True).alias("_ok"))
        flags = (
            flags.join(ok, on=["company_id", "date"], how="left")
            .with_columns(pl.col("in_universe") & pl.col("_ok").fill_null(False))
            .drop("_ok")
        )
    return (
        flags.join(
            dec.select(
                "si", "entry_si", "exit_si", "entry_date", "label_end_date", "label_available"
            ),
            on="si",
            how="left",
        )
        .select(
            "date",
            "si",
            "entry_si",
            "exit_si",
            "entry_date",
            "label_end_date",
            "label_available",
            "company_id",
            "in_universe",
        )  # fmt: skip
        .sort("date", "company_id")
    )
