"""Señales de baseline transversales (ADR 0023; CV-3): definición única.

Se derivan de las técnicas, sin cálculo propio, para que ``evaluation/panel.py`` y el dataset usen
exactamente las mismas columnas (regla "un solo código"):

* ``momentum_12_1``: la técnica del mismo nombre.
* ``reversal_1m = -ret_21d``.
* ``low_vol_60 = -vol_60``.

Mayor valor = mayor retorno esperado en las tres.
"""

from __future__ import annotations

import polars as pl

BASELINE_SIGNALS = ("momentum_12_1", "low_vol_60", "reversal_1m")
BASELINE_INPUTS = ("momentum_12_1", "ret_21d", "vol_60")


def baseline_signals(features: pl.DataFrame) -> pl.DataFrame:
    """Añade ``reversal_1m`` y ``low_vol_60`` y devuelve ``company_id, si, date, lp`` + las tres."""
    out = features.with_columns(
        reversal_1m=-pl.col("ret_21d"),
        low_vol_60=-pl.col("vol_60"),
    )
    return out.select("company_id", "si", "date", "lp", *BASELINE_SIGNALS)
