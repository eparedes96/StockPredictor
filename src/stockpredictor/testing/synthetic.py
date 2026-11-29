"""Generador de datos sintéticos con proceso conocido (CV-2; lo usarán CV-3 a CV-8).

El proceso de retornos diarios de la empresa ``i`` es::

    r[i, t] = market[t] + gamma * alpha[i, t-1] + sigma * eps[i, t]

* ``market[t]``: factor común (correlación transversal; no se puede predecir con ``y_cs``).
* ``alpha[i, t]``: AR(1) persistente por empresa (``alpha_persistence``). ``signal`` (columna
  ``signal``) es ``alpha`` en ``t``: predice el retorno futuro con ``signal_strength = gamma``.
  Con ``signal_strength = 0`` no hay señal que recuperar.
* Los retornos a N días de ventanas contiguas solapan, como en los datos reales.
* ``leaky_feature`` construye una característica que contiene el target futuro: es la fuga
  inyectable con la que los tests comprueban que el sistema la detecta.

Solo polars y numpy.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import polars as pl


@dataclass(frozen=True)
class SyntheticSpec:
    n_companies: int = 20
    n_sessions: int = 1500
    start: dt.date = dt.date(2000, 1, 3)
    seed: int = 11
    market_vol: float = 0.01
    market_drift: float = 0.0002
    idio_vol: float = 0.015
    signal_strength: float = 0.0  # gamma: efecto diario de alpha sobre el retorno
    alpha_persistence: float = 0.98
    alpha_sd: float = 1.0  # desviación estacionaria de alpha
    price0: float = 10.0


@dataclass(frozen=True)
class Synthetic:
    prices: pl.DataFrame  # company_id, date, adj_close
    signal: pl.DataFrame  # company_id, date, signal (alpha en t)
    intervals: pl.DataFrame  # company_id, valid_from, valid_to (todos miembros todo el periodo)
    spec: SyntheticSpec


def _session_dates(start: dt.date, n: int) -> list[dt.date]:
    dates = pl.date_range(start, start + dt.timedelta(days=int(n * 1.6) + 10), "1d", eager=True)
    return dates.filter(dates.dt.weekday() <= 5)[:n].to_list()


def make_synthetic(spec: SyntheticSpec | None = None) -> Synthetic:
    spec = spec or SyntheticSpec()
    rng = np.random.default_rng(spec.seed)
    n, k = spec.n_sessions, spec.n_companies
    dates = _session_dates(spec.start, n)
    market = rng.normal(spec.market_drift, spec.market_vol, n)
    rho = spec.alpha_persistence
    innov_sd = spec.alpha_sd * np.sqrt(1 - rho**2)
    alpha = np.zeros((k, n))
    alpha[:, 0] = rng.normal(0, spec.alpha_sd, k)
    for t in range(1, n):
        alpha[:, t] = rho * alpha[:, t - 1] + rng.normal(0, innov_sd, k)
    eps = rng.normal(0, spec.idio_vol, (k, n))
    ret = np.zeros((k, n))
    ret[:, 1:] = market[1:] + spec.signal_strength * alpha[:, :-1] + eps[:, 1:]
    adj = spec.price0 * np.exp(np.cumsum(ret, axis=1))
    ids = [f"c{i:02d}" for i in range(k)]
    prices = pl.DataFrame(
        {
            "company_id": np.repeat(ids, n),
            "date": dates * k,
            "adj_close": adj.reshape(-1),
        }
    )
    signal = pl.DataFrame(
        {"company_id": np.repeat(ids, n), "date": dates * k, "signal": alpha.reshape(-1)}
    )
    intervals = pl.DataFrame(
        {"company_id": ids, "valid_from": [dates[0]] * k, "valid_to": [None] * k},
        schema={"company_id": pl.String, "valid_from": pl.Date, "valid_to": pl.Date},
    )
    return Synthetic(prices=prices, signal=signal, intervals=intervals, spec=spec)


def leaky_feature(panel: pl.DataFrame, noise_sd: float = 0.0, seed: int = 0) -> pl.DataFrame:
    """Añade ``leak`` = ``y_cs`` (futuro) + ruido: la fuga que los tests deben detectar."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, noise_sd, panel.height) if noise_sd > 0 else np.zeros(panel.height)
    return panel.with_columns((pl.col("y_cs") + pl.Series(noise)).alias("leak"))


def with_price_kinds(
    prices: pl.DataFrame, split_only: dict[str, dt.date], close_only: set[str]
) -> pl.DataFrame:
    """Convierte ``adj_close`` sintético en una tabla estilo ``prices_daily``.

    * ``split_only[c] = fecha``: desde esa fecha ``adj_close`` es nulo (queda el cierre de split).
    * ``close_only``: la empresa no tiene Yahoo; solo ``close_raw``.
    """
    px = prices.with_columns(
        pl.col("adj_close").alias("close_split_adjusted"),
        pl.lit(None, dtype=pl.Float64).alias("close_raw"),
    )
    cid = pl.col("company_id")
    split_from = pl.col("company_id").replace_strict(
        {c: d for c, d in split_only.items()}, default=None, return_dtype=pl.Date
    )
    px = px.with_columns(
        pl.when(cid.is_in(list(close_only)))
        .then(pl.col("adj_close"))
        .otherwise(None)
        .alias("close_raw"),
        pl.when(
            cid.is_in(list(close_only))
            | (split_from.is_not_null() & (pl.col("date") >= split_from))
        )
        .then(None)
        .otherwise(pl.col("adj_close"))
        .alias("adj_close"),
    ).with_columns(
        pl.when(cid.is_in(list(close_only)))
        .then(None)
        .otherwise(pl.col("close_split_adjusted"))
        .alias("close_split_adjusted")
    )
    return px.select("company_id", "date", "adj_close", "close_split_adjusted", "close_raw")
