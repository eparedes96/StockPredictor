"""Métricas puntuales de evaluación (CV-7): RankIC por fecha, error y R² fuera de muestra.

Solo polars y numpy; sin dependencias de ``training/``. Sharpe y drawdown quedan para CV-10.

Convenciones:

* Un *panel de evaluación* trae al menos ``date``, ``company_id``, la señal o predicción y el
  target (por defecto ``y_cs``). Para contrastes por submuestras también ``entry_date`` y
  ``label_end_date`` (columnas de ``evaluation/panel.py``).
* El RankIC por fecha es Spearman (rangos con media de empates) entre señal y target sobre los
  nombres con ambos datos; fechas con menos de ``min_names`` nombres o sin dispersión se omiten.
* Las métricas de error y R² son sobre el retorno (``y`` absoluto o ``y_cs``); el R² fuera de
  muestra compara contra una previsión de referencia sin estado (media histórica expansiva).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import polars as pl

DEFAULT_CARRY = ("entry_date", "label_end_date")


def rank_ic_by_date(
    panel: pl.DataFrame,
    signal: str,
    min_names: int,
    *,
    target: str = "y_cs",
    carry: Sequence[str] = DEFAULT_CARRY,
) -> pl.DataFrame:
    """Spearman entre ``signal`` y ``target`` por fecha.

    Devuelve ``date``, las columnas de ``carry`` presentes en el panel (valor único por fecha),
    ``n`` (nombres usados) e ``ic``. Ordenado por fecha.
    """
    df = panel.filter(pl.col(target).is_not_null() & pl.col(signal).is_not_null())
    keep = [c for c in carry if c in panel.columns]
    return (
        df.with_columns(
            _rs=pl.col(signal).rank("average").over("date"),
            _ry=pl.col(target).rank("average").over("date"),
        )
        .group_by("date")
        .agg(*[pl.col(c).first() for c in keep], n=pl.len(), ic=pl.corr("_rs", "_ry"))
        .filter((pl.col("n") >= min_names) & pl.col("ic").is_finite())
        .sort("date")
    )


def mean_ic(ic: pl.DataFrame) -> float:
    """IC medio sobre todas las fechas (descriptivo: las fechas solapan; no es el contraste)."""
    return float(ic["ic"].mean()) if ic.height else float("nan")  # type: ignore[arg-type]


def _pair(y: np.ndarray, pred: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    y = np.asarray(y, dtype=float)
    pred = np.asarray(pred, dtype=float)
    if y.shape != pred.shape:
        raise ValueError("y y pred deben tener la misma forma")
    ok = np.isfinite(y) & np.isfinite(pred)
    return y[ok], pred[ok]


def rmse(y: np.ndarray, pred: np.ndarray) -> float:
    y, pred = _pair(y, pred)
    return float(np.sqrt(np.mean((y - pred) ** 2))) if len(y) else float("nan")


def mae(y: np.ndarray, pred: np.ndarray) -> float:
    y, pred = _pair(y, pred)
    return float(np.mean(np.abs(y - pred))) if len(y) else float("nan")


def oos_r2(y: np.ndarray, pred: np.ndarray, benchmark: np.ndarray) -> float:
    """``1 - SSE(pred) / SSE(benchmark)`` sobre las filas donde los tres son finitos.

    Positivo = el modelo mejora a la referencia (típicamente la media histórica expansiva).
    Es el R² fuera de muestra de Campbell-Thompson; puede ser muy negativo.
    """
    y = np.asarray(y, dtype=float)
    pred = np.asarray(pred, dtype=float)
    benchmark = np.asarray(benchmark, dtype=float)
    ok = np.isfinite(y) & np.isfinite(pred) & np.isfinite(benchmark)
    if not ok.any():
        return float("nan")
    sse_b = float(np.sum((y[ok] - benchmark[ok]) ** 2))
    if sse_b == 0:
        return float("nan")
    return 1.0 - float(np.sum((y[ok] - pred[ok]) ** 2)) / sse_b


def expanding_mean_benchmark(dates: pl.DataFrame, value: str = "value") -> pl.DataFrame:
    """Media histórica expansiva solo con etiquetas maduras (``label_end_date <= date``).

    ``dates`` trae una fila por fecha: ``date``, ``label_end_date`` y ``value`` (p. ej. el
    retorno mediano de la fecha). Para cada ``date`` devuelve la media de los ``value`` de las
    fechas cuya etiqueta ya había terminado en ``date``; nulo si no hay ninguna. No usa nada
    posterior a ``date`` (es la misma regla que el componente de mercado, ADR 0029).
    """
    d = dates.select("date", "label_end_date", value).drop_nulls().sort("date")
    ends = d["label_end_date"].cast(pl.Int32).to_numpy().astype(np.int64)
    vals = d[value].to_numpy().astype(float)
    order = np.argsort(ends, kind="stable")
    ends_sorted = ends[order]
    cum = np.concatenate([[0.0], np.cumsum(vals[order])])
    q = dates["date"].cast(pl.Int32).to_numpy().astype(np.int64)
    k = np.searchsorted(ends_sorted, q, side="right")  # etiquetas con fin <= fecha
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(k > 0, cum[k] / np.maximum(k, 1), np.nan)
    return pl.DataFrame({"date": dates["date"], "benchmark": mean, "n_mature": k})


def t_pvalue(t: float, df: int) -> float:
    """p bilateral de una t de Student (``nan`` si no está definida)."""
    from scipy import stats

    if not math.isfinite(t) or df < 1:
        return float("nan")
    return float(2 * stats.t.sf(abs(t), df))
