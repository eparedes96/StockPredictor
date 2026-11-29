"""LightGBM como prueba de interfaz del marco de entrenamiento (CV-9, ADR 0046).

No es un candidato: comprueba que el pipeline admite un modelo de árboles (polars -> numpy ->
LightGBM, API de scikit-learn, sin pandas) con hiperparámetros FIJOS de
``configs/lightgbm_smoke.yaml`` y sin tuning ni parada temprana. Usa el mismo marco que Ridge
(folds con purga, filas, evaluación).

* Entrada: las ocho ``*_rank`` (rango transversal por fecha, sin estado). Los nulos se dejan como
  NaN: los árboles los gestionan solos (CLAUDE.md §4), así que **no hay preprocesador con estado**
  y no se ajusta nada con el test (regla 7).
* Pandas no se importa: ``DataFrame.to_numpy()`` de polars y matrices ``float64``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import polars as pl
import yaml

from stockpredictor.evaluation.preregistration import CONFIG_DIR
from stockpredictor.training import folds as fo

CANDIDATE_ID = "lightgbm_fixed_smoke"
CONFIG_FILE = "lightgbm_smoke.yaml"


def load_smoke_config(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    cfg = yaml.safe_load((config_dir / CONFIG_FILE).read_text(encoding="utf8"))
    if cfg.get("candidate_id") != CANDIDATE_ID:
        raise ValueError(f"{CONFIG_FILE}: candidate_id inesperado")
    return cfg


def _x(df: pl.DataFrame, columns: Sequence[str]) -> np.ndarray:
    return df.select(columns).to_numpy().astype(float)  # nulos -> NaN; sin pandas


@dataclass
class LgbmFit:
    """Un LightGBM ajustado solo con train: columnas, parámetros e importancias (ganancia)."""

    columns: tuple[str, ...]
    params: dict[str, Any]
    model: lgb.LGBMRegressor
    n_train_rows: int

    def predict(self, df: pl.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict(_x(df, self.columns)), dtype=float)

    def importances(self) -> dict[str, float]:
        gain = self.model.booster_.feature_importance(importance_type="gain")
        total = float(np.sum(gain)) or 1.0
        return {c: float(g) / total for c, g in zip(self.columns, gain, strict=True)}


def fit_lightgbm(
    train: pl.DataFrame, columns: Sequence[str], params: dict[str, Any], target: str = "y_cs"
) -> LgbmFit:
    """Ajusta con las filas de ``train`` con ``target`` no nulo (hiperparámetros fijos)."""
    tr = train.filter(pl.col(target).is_not_null())
    if tr.is_empty():
        raise ValueError("train sin filas con target")
    y = tr[target].to_numpy().astype(float)
    model = lgb.LGBMRegressor(**params).fit(_x(tr, columns), y)
    return LgbmFit(tuple(columns), dict(params), model, tr.height)


def walk_forward_predict_lgbm(
    rows: pl.DataFrame,
    plan: fo.FoldPlan,
    columns: tuple[str, ...],
    params: dict[str, Any],
) -> tuple[pl.DataFrame, list[dict[str, Any]]]:
    """Predicciones fuera de muestra de todos los folds (agrupadas) y registro por fold.

    Mismo contrato que ``run.walk_forward_predict``: el modelo de cada fold se ajusta solo con su
    train; no hay selección de hiperparámetros (nada que tocar con datos de validación).
    """
    parts: list[pl.DataFrame] = []
    records: list[dict[str, Any]] = []
    for f in plan.folds:
        tr = f.rows(rows, "train")
        te = f.rows(rows, "test")
        fit = fit_lightgbm(tr, columns, params)
        parts.append(te.with_columns(pred_cs=pl.Series(fit.predict(te)), fold=pl.lit(f.index)))
        records.append(
            {
                "fold": f.index,
                "n_train_rows": fit.n_train_rows,
                "n_test_rows": te.height,
                "importance_gain": fit.importances(),
            }
        )
    return pl.concat(parts), records
