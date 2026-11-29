"""Ridge transversal con preprocesado ajustado solo con train (CV-8, ADR 0045).

Contrato (reglas 6 y 7 de CLAUDE.md): todo lo que tiene estado se ajusta con las filas de train de
cada fold y viaja con el modelo:

* ``MedianImputer``: mediana de cada columna en el train; los nulos de train y test se rellenan con
  ella. El rango transversal por fecha (``*_rank``) no tiene estado y viene ya calculado en el
  dataset (ADR 0024, 0043).
* ``Preprocessor``: ``RobustZ`` opcional (ablación ``robust_z``; winsorizing y z robusta con estado
  de train) seguido de la imputación. Cumple el protocolo ``StatefulTransformer`` de
  ``training/folds.py``, así que ``fit_fold`` lo ajusta solo con el train.
* ``select_alpha``: el alfa se elige por ``inner_splits`` (validación interna expansiva con purga y
  embargo) sobre la rejilla fija del pre-registro, por RankIC medio de validación (la métrica
  primaria, ADR 0038); en empate gana el alfa mayor (más regularización).
* ``fit_ridge``: Ridge de scikit-learn con matrices numpy (sin pandas).

Solo polars y numpy fuera del borde de scikit-learn.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import polars as pl
from sklearn.linear_model import Ridge

from stockpredictor.evaluation import metrics
from stockpredictor.training import folds as fo
from stockpredictor.transform.normalize import RobustZ


@dataclass
class MedianImputer:
    """Imputación con la mediana del train (estado: ``medians``)."""

    medians: dict[str, float] = field(default_factory=dict)

    def fit(self, train: pl.DataFrame, columns: Sequence[str]) -> MedianImputer:
        med: dict[str, float] = {}
        for c in columns:
            s = train[c].drop_nulls().drop_nans()
            med[c] = float(s.median()) if s.len() else 0.0  # type: ignore[arg-type]
        self.medians = med
        return self

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        if not self.medians:
            raise RuntimeError("MedianImputer sin ajustar: llama a fit() con el train")
        return df.with_columns(
            [pl.col(c).fill_nan(None).fill_null(m).alias(c) for c, m in self.medians.items()]
        )

    def to_dict(self) -> dict[str, Any]:
        return {"medians": self.medians}


@dataclass
class Preprocessor:
    """``RobustZ`` (opcional) y luego imputación; ambos con estado solo de train."""

    robust_z: bool = False
    z: RobustZ = field(default_factory=RobustZ)
    imputer: MedianImputer = field(default_factory=MedianImputer)

    def fit(self, train: pl.DataFrame, columns: Sequence[str]) -> Preprocessor:
        cur = train
        if self.robust_z:
            self.z.fit(cur, columns)
            cur = self.z.transform(cur)
        self.imputer.fit(cur, columns)
        return self

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        cur = self.z.transform(df) if self.robust_z else df
        return self.imputer.transform(cur)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"robust_z": self.robust_z, "imputer": self.imputer.to_dict()}
        if self.robust_z:
            out["z"] = self.z.to_dict()
        return out


def _xy(df: pl.DataFrame, columns: Sequence[str], target: str) -> tuple[np.ndarray, np.ndarray]:
    return df.select(columns).to_numpy().astype(float), df[target].to_numpy().astype(float)


@dataclass
class RidgeFit:
    """Un Ridge ajustado: preprocesador, alfa y coeficientes (todo serializable)."""

    columns: tuple[str, ...]
    alpha: float
    preprocessor: Preprocessor
    coef: np.ndarray
    intercept: float

    def predict(self, df: pl.DataFrame) -> np.ndarray:
        x = self.preprocessor.transform(df).select(self.columns).to_numpy().astype(float)
        return x @ self.coef + self.intercept

    def to_dict(self) -> dict[str, Any]:
        return {
            "columns": list(self.columns),
            "alpha": self.alpha,
            "coef": [float(c) for c in self.coef],
            "intercept": float(self.intercept),
            "preprocessor": self.preprocessor.to_dict(),
        }


def fit_ridge(
    train: pl.DataFrame,
    columns: Sequence[str],
    alpha: float,
    robust_z: bool = False,
    target: str = "y_cs",
) -> RidgeFit:
    """Ajusta preprocesador y Ridge SOLO con ``train`` (filas con ``target`` no nulo)."""
    tr = train.filter(pl.col(target).is_not_null())
    if tr.is_empty():
        raise ValueError("train sin filas con target")
    pre = Preprocessor(robust_z=robust_z).fit(tr, columns)
    x, y = _xy(pre.transform(tr), columns, target)
    model = Ridge(alpha=alpha, fit_intercept=True).fit(x, y)
    return RidgeFit(
        tuple(columns), float(alpha), pre, np.asarray(model.coef_), float(model.intercept_)
    )


def select_alpha(
    rows: pl.DataFrame,
    train_dates: pl.DataFrame,
    columns: Sequence[str],
    alpha_grid: Sequence[float],
    inner_n_splits: int,
    embargo_sessions: int,
    min_names: int,
    robust_z: bool = False,
    plan: fo.FoldPlan | None = None,
) -> tuple[float, dict[float, float]]:
    """Alfa por validación interna expansiva (``inner_splits``): RankIC medio de validación.

    ``rows`` son las filas (con ``date``, ``y_cs``, columnas) de las fechas del train;
    ``train_dates`` la tabla de fechas de decisión del train. Devuelve el alfa elegido y el
    RankIC medio de validación por alfa. Nunca usa fechas fuera de ``train_dates``.
    """
    splits = fo.inner_splits(train_dates, inner_n_splits, embargo_sessions, plan)
    scores: dict[float, list[float]] = {a: [] for a in alpha_grid}
    for sp in splits:
        tr = rows.filter(pl.col("date").is_in(sp.train["date"].implode()))
        va = rows.filter(pl.col("date").is_in(sp.val["date"].implode()))
        if tr.is_empty() or va.is_empty():
            continue
        for a in alpha_grid:
            fit = fit_ridge(tr, columns, a, robust_z)
            ic = metrics.rank_ic_by_date(
                va.with_columns(pred=pl.Series(fit.predict(va))), "pred", min_names
            )
            if ic.height:
                scores[a].append(metrics.mean_ic(ic))
    mean = {a: (float(np.mean(v)) if v else float("nan")) for a, v in scores.items()}
    finite = {a: s for a, s in mean.items() if np.isfinite(s)}
    if not finite:
        return float(max(alpha_grid)), mean
    best = max(finite.values())
    chosen = max(a for a, s in finite.items() if s >= best - 1e-15)  # empate: el alfa mayor
    return float(chosen), mean
