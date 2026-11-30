"""Componente de mercado (CV-4, ADR 0029): media histórica expansiva del retorno mediano a N días.

Para una fecha ``t``, la media de ``y_med`` (mediana por fecha del ``y`` del universo elegible)
**solo sobre etiquetas maduras**: filas con ``label_end_date <= t``. Así la predicción en ``t`` no
usa ningún retorno que todavía no se conociera. Es la misma función para el archivo de predicciones
(CV-4) y la evaluación del componente de mercado (CV-8): un solo código.

Entrada: una fila por fecha de decisión con ``date, label_end_date, y_med`` (``y_med`` y
``label_end_date`` válidos). Solo polars y numpy.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl

MARKET_COLUMNS = ("date", "label_end_date", "y_med")


def mature_market_rows(target: pl.DataFrame) -> pl.DataFrame:
    """Una fila por fecha de decisión con ``y_med`` y ``label_end_date`` válidos.

    ``target`` es la salida de ``transform.target.compute_target`` (varias empresas por fecha).
    """
    return (
        target.filter(pl.col("y_med").is_not_null() & pl.col("label_end_date").is_not_null())
        .select(*MARKET_COLUMNS)
        .unique(["date"], keep="first")
        .sort("date")
    )


def expanding_market_component(rows: pl.DataFrame, query_dates: list[dt.date]) -> pl.DataFrame:
    """``date, market_component, n_dates`` para cada fecha de ``query_dates``.

    ``market_component`` es la media de ``y_med`` con ``label_end_date <= date`` y ``n_dates`` el
    número de fechas de decisión usadas; sin ninguna, queda nulo.
    """
    if rows.height == 0:
        return pl.DataFrame(
            {"date": query_dates, "market_component": [None] * len(query_dates), "n_dates": 0},
            schema={"date": pl.Date, "market_component": pl.Float64, "n_dates": pl.Int64},
        )
    srt = rows.sort("label_end_date")
    ends = srt["label_end_date"].cast(pl.Int32).to_numpy()
    vals = srt["y_med"].to_numpy().astype(float)
    csum = np.concatenate([[0.0], np.cumsum(vals)])
    q = pl.Series(query_dates, dtype=pl.Date).cast(pl.Int32).to_numpy()
    n = np.searchsorted(ends, q, side="right")  # filas con label_end_date <= t
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(n > 0, csum[n] / np.maximum(n, 1), np.nan)
    return pl.DataFrame(
        {"date": query_dates, "market_component": mean, "n_dates": n.astype(np.int64)},
        schema={"date": pl.Date, "market_component": pl.Float64, "n_dates": pl.Int64},
    ).with_columns(pl.col("market_component").fill_nan(None))
