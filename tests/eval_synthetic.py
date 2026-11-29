"""Panel sintético de evaluación con etiquetas solapadas y señal inyectable (CV-7)."""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl

HORIZON_DAYS = 91  # 13 semanas
WEEKS = 13


def make_eval_panel(
    n_dates: int = 520,
    n_names: int = 30,
    rho: float = 0.0,
    leak: float = 0.0,
    seed: int = 1,
) -> pl.DataFrame:
    """Panel semanal con columnas ``date, company_id, entry_date, label_end_date, y, y_cs``.

    ``y`` es la suma de los próximos 13 incrementos semanales, así que las etiquetas de fechas
    contiguas se solapan como en datos reales. ``signal`` = ``rho * z(y_cs) + sqrt(1-rho²) ruido``
    (señal con relación conocida con el target); ``leaky`` mezcla además ``leak`` veces el rango
    de ``y_cs`` (fuga inyectada: información posterior a ``t`` en la señal).
    """
    rng = np.random.default_rng(seed)
    z = rng.normal(0, 0.02, size=(n_dates + WEEKS + 1, n_names))
    c = np.cumsum(z, axis=0)
    y = c[WEEKS + 1 : WEEKS + 1 + n_dates] - c[1 : 1 + n_dates]  # suma de 13 incrementos futuros
    y_cs = y - np.median(y, axis=1, keepdims=True)
    zy = (y_cs - y_cs.mean(1, keepdims=True)) / y_cs.std(1, keepdims=True)
    noise = rng.normal(size=zy.shape)
    signal = rho * zy + np.sqrt(1 - rho**2) * noise
    leaky = signal + leak * zy
    d0 = dt.date(2010, 1, 8)
    dates = [d0 + dt.timedelta(days=7 * i) for i in range(n_dates)]
    return pl.DataFrame(
        {
            "date": np.repeat(np.array(dates, dtype="datetime64[D]"), n_names),
            "company_id": np.tile(np.arange(n_names), n_dates),
            "y": y.ravel(),
            "y_cs": y_cs.ravel(),
            "signal": signal.ravel(),
            "leaky": leaky.ravel(),
        }
    ).with_columns(
        entry_date=pl.col("date") + pl.duration(days=1),
        label_end_date=pl.col("date") + pl.duration(days=1 + HORIZON_DAYS),
    )
