"""Panel de decisión de P1-0: señales transversales simples sobre el panel de ``transform/``.

El calendario, la pertenencia al índice y el target (``y``, ``y_med``, ``y_cs``) viven desde CV-2 en
``transform/panel.py`` y ``transform/target.py`` (ADR 0040); aquí quedan las tres señales de
baseline (que CV-3 moverá a ``features/baselines.py``) y la función ``build_panel`` que las une al
panel con la misma forma de siempre. Reglas (ADR 0005, 0026, 0029 y ``CLAUDE.md``):

* Las señales en ``t`` usan solo ``adj_close`` hasta el cierre de ``t`` (ventanas en sesiones).
* Entrada al cierre de la sesión siguiente a ``t``; salida en la última sesión
  ``<= entrada + N`` días naturales (N en días naturales). Si ``entrada + N`` supera la última
  sesión conocida, la etiqueta no ha madurado y la fecha se descarta.
* Universo point-in-time: miembros del índice en ``t`` (``valid_from <= t < valid_to``) con
  precio en ``t``, en la entrada y en la salida. Sin deslistadas: lo que Yahoo no tiene no entra.
* ``y = ln(P_salida / P_entrada)``; ``y_med`` = mediana de la fecha; ``y_cs = y - y_med``.

Solo polars y numpy; sin pandas.
"""

from __future__ import annotations

import polars as pl

from stockpredictor.transform import target
from stockpredictor.transform.panel import build_skeleton
from stockpredictor.transform.target import compute_target

_NO_EXITS = pl.DataFrame(schema={"company_id": pl.String, "exit_reason": pl.String})

SIGNALS = ("momentum_12_1", "low_vol_60", "reversal_1m")
MOM_SKIP = 21  # sesiones que se saltan (el "1" de 12-1)
MOM_LOOKBACK = 252  # sesiones (el "12")
REV_WINDOW = 21
VOL_WINDOW = 60
VOL_MIN_OBS = 48  # 0,80 * 60 (window_min_coverage de preregistered.yaml)


def clean_prices(prices: pl.DataFrame) -> pl.DataFrame:
    """``company_id, date, adj_close`` sin nulos ni valores <= 0; falla si hay duplicados."""
    out = prices.select("company_id", "date", "adj_close").filter(
        pl.col("adj_close").is_not_null() & (pl.col("adj_close") > 0)
    )
    if out.select(pl.struct("company_id", "date").is_duplicated().any()).item():
        raise ValueError("precios duplicados por (company_id, date)")
    return out


def signal_table(prices: pl.DataFrame, sessions: pl.DataFrame) -> pl.DataFrame:
    """Señales y log-precio por (empresa, sesión) sobre la rejilla completa empresa x sesión.

    Un hueco de precio de una empresa deja nulas las señales que lo usan (no se rellena).
    """
    companies = prices.select("company_id").unique().sort("company_id")
    grid = companies.join(sessions, how="cross")
    over = "company_id"
    g = (
        grid.join(prices, on=["company_id", "date"], how="left")
        .sort("company_id", "si")
        .with_columns(lp=pl.col("adj_close").log())
        .with_columns(r1=pl.col("lp") - pl.col("lp").shift(1).over(over))
    )
    g = g.with_columns(
        momentum_12_1=pl.col("lp").shift(MOM_SKIP).over(over)
        - pl.col("lp").shift(MOM_LOOKBACK).over(over),
        reversal_1m=-(pl.col("lp") - pl.col("lp").shift(REV_WINDOW).over(over)),
        low_vol_60=-pl.col("r1").rolling_std(VOL_WINDOW, min_samples=VOL_MIN_OBS).over(over),
    )
    return g.select("company_id", "si", "date", "lp", *SIGNALS)


def build_panel(
    signals: pl.DataFrame,
    sessions: pl.DataFrame,
    intervals: pl.DataFrame,
    horizon_days: int,
    frequency: str,
    eligible: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Filas (fecha de decisión, miembro del índice en esa fecha) con señales y target.

    Envuelve ``transform.panel.build_skeleton`` y ``transform.target.compute_target`` con el
    precio ``adj_close`` de ``signals`` (columna ``lp`` = ``ln(adj_close)``) y añade las señales.
    ``eligible`` (opcional, ``company_id, date``) restringe el universo antes de calcular
    ``y_med``; la mediana es del filtrado. Solo fechas con etiqueta madura y miembros del índice.
    Las filas sin precio en ``t``, entrada o salida tienen ``y`` nulo y no entran en ``y_med``.
    """
    prices = (
        signals.filter(pl.col("lp").is_not_null())
        .select("company_id", "date", pl.col("lp").exp().alias("adj_close"))
        .pipe(target.price_table)
    )
    skel = build_skeleton(sessions, intervals, horizon_days, frequency, eligible).filter(
        pl.col("label_available") & pl.col("in_universe")
    )
    out = compute_target(skel, prices, events=None, exit_events=_NO_EXITS, min_names=1)
    out = out.join(
        signals.select("company_id", "si", "lp", *SIGNALS), on=["company_id", "si"], how="left"
    )
    # Sin precio en t no hay señal utilizable: las señales se anulan para no puntuar esas filas.
    out = out.with_columns(
        [pl.when(pl.col("lp").is_not_null()).then(pl.col(s)).alias(s) for s in SIGNALS]
    )
    return out.select(
            "date",
            "si",
            "entry_si",
            "exit_si",
            "entry_date",
            "label_end_date",
            "company_id",
            "y",
            "y_med",
            "y_cs",
            *SIGNALS,
        ).sort("date", "company_id")  # fmt: skip


def coverage_by_date(panel: pl.DataFrame) -> pl.DataFrame:
    """Miembros del índice y miembros con target válido por fecha de decisión."""
    return (
        panel.group_by("date")
        .agg(
            n_members=pl.len(),
            n_valid=pl.col("y_cs").is_not_null().sum(),
        )
        .with_columns(share_valid=pl.col("n_valid") / pl.col("n_members"))
        .sort("date")
    )
