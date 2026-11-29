"""Normalización de features (CV-3, ADR 0024 y 0016).

* ``rank_normalize``: rango transversal por fecha en [-0,5, 0,5]. **Sin estado**: solo usa filas de
  la misma fecha, así que es válida en entrenamiento e inferencia sin ``fit``. Rango medio en los
  empates; los nulos siguen nulos y no cuentan en ``n``; con ``n = 1`` el valor es 0. El universo
  sobre el que se calcula lo decide quien llama (filtrar antes por ``in_universe``/elegibles).
* ``RobustZ``: ablación. Winsorizing por percentiles y z robusta (mediana y MAD) **ajustados solo
  con train** (``fit``), aplicados a cualquier fecha (``transform``). Estado serializable.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import polars as pl

MAD_TO_SIGMA = 1.4826


def rank_normalize(
    df: pl.DataFrame,
    columns: Sequence[str],
    date_col: str = "date",
    min_names: int = 1,
) -> pl.DataFrame:
    """Sustituye ``columns`` por su rango transversal por fecha en [-0,5, 0,5].

    Con menos de ``min_names`` valores válidos en la fecha, la columna queda nula en esa fecha.
    """
    exprs = []
    for c in columns:
        n = pl.col(c).count().over(date_col)
        rank = pl.col(c).rank("average").over(date_col)
        val = pl.when(n > 1).then((rank - 1.0) / (n - 1.0) - 0.5).otherwise(0.0)
        exprs.append(
            pl.when(pl.col(c).is_not_null() & (n >= min_names)).then(val).otherwise(None).alias(c)
        )
    return df.with_columns(exprs)


@dataclass
class RobustZ:
    """Winsorizing + z robusta con estado ajustado solo con train."""

    pct: tuple[float, float] = (1.0, 99.0)
    state: dict[str, dict[str, float]] = field(default_factory=dict)

    def fit(self, train: pl.DataFrame, columns: Sequence[str]) -> RobustZ:
        lo_q, hi_q = self.pct[0] / 100.0, self.pct[1] / 100.0
        state: dict[str, dict[str, float]] = {}
        for c in columns:
            s = train[c].drop_nulls().drop_nans()
            if s.len() == 0:
                state[c] = {
                    "lo": float("nan"),
                    "hi": float("nan"),
                    "med": float("nan"),
                    "scale": 1.0,
                }
                continue
            lo, hi = float(s.quantile(lo_q)), float(s.quantile(hi_q))  # type: ignore[arg-type]
            w = s.clip(lo, hi)
            med = float(w.median())  # type: ignore[arg-type]
            mad = float((w - med).abs().median()) * MAD_TO_SIGMA  # type: ignore[arg-type]
            std = w.std()
            scale = mad if mad > 0 else float(std) if isinstance(std, int | float) else 0.0
            state[c] = {"lo": lo, "hi": hi, "med": med, "scale": scale if scale > 0 else 1.0}
        self.state = state
        return self

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        if not self.state:
            raise RuntimeError("RobustZ sin ajustar: llama a fit() con el train")
        return df.with_columns(
            [
                ((pl.col(c).clip(p["lo"], p["hi"]) - p["med"]) / p["scale"]).alias(c)
                for c, p in self.state.items()
            ]
        )

    def to_dict(self) -> dict[str, object]:
        return {"pct": list(self.pct), "state": self.state}

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> RobustZ:
        pct = d["pct"]
        return cls(pct=(float(pct[0]), float(pct[1])), state=dict(d["state"]))  # type: ignore[index,call-overload]
