"""Registro mínimo de modelos para los baselines (CV-4, ADR 0044).

Un baseline es una **regla sin parámetros ajustados**: el registro deja constancia de su
definición, no de un entrenamiento. Estructura (``models/README.md``)::

    models/{universe_id}/h{N}/baselines/{model_id}/{model_version}/metadata.json

``model_version = "rule-<hash8>"`` es el hash de la definición (señal, ventanas, cobertura,
normalización, código de features): si la definición cambia, la versión cambia y las predicciones
antiguas conservan la suya. Registrar dos veces la misma definición no reescribe nada.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from stockpredictor import horizons as horizons_cfg

CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs"
SURVIVORSHIP_LABEL = "con sesgo de supervivencia"
FEATURES_CODE_VERSION = "cv3"  # sube si cambia la fórmula de una técnica sin cambiar su entrada

SIGNAL_MODELS: dict[str, dict[str, Any]] = {
    "baseline_momentum_12_1": {"signal": "momentum_12_1", "inputs": ["momentum_12_1"]},
    "baseline_reversal_1m": {"signal": "reversal_1m", "inputs": ["ret_21d"]},
    "baseline_low_vol_60": {"signal": "low_vol_60", "inputs": ["vol_60"]},
}
MARKET_MODEL_ID = "baseline_expanding_mean_market"


@dataclass(frozen=True)
class ModelDef:
    model_id: str
    horizon_days: int
    kind: str  # cs_score | market_return
    definition: dict[str, Any]

    @property
    def model_version(self) -> str:
        return "rule-" + _hash(self.definition)[:8]

    @property
    def config_hash(self) -> str:
        return _hash(self.definition)


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _cfg(name: str, config_dir: Path) -> dict[str, Any]:
    return yaml.safe_load((config_dir / name).read_text(encoding="utf8"))  # type: ignore[no-any-return]


def baseline_definitions(
    horizons: list[int], config_dir: Path = CONFIG_DIR, universe_id: str = "ibex35"
) -> list[ModelDef]:
    """Definiciones de los tres baselines transversales y del componente de mercado."""
    feats = _cfg("features.yaml", config_dir)
    pre = _cfg("preregistered.yaml", config_dir)
    hz = horizons_cfg.load(config_dir)
    tech = feats["technical"]["features"]
    norm = feats["normalization"]
    defs: list[ModelDef] = []
    for h in horizons:
        for model_id, spec in SIGNAL_MODELS.items():
            defs.append(
                ModelDef(
                    model_id,
                    h,
                    "cs_score",
                    {
                        "model_id": model_id,
                        "kind": "cs_score",
                        "signal": spec["signal"],
                        "signal_formula": feats["baselines"][spec["signal"]],
                        "inputs": {k: tech[k] for k in spec["inputs"]},
                        "price": "adj_close",
                        "window_min_coverage": pre["window_min_coverage"],
                        "rank_normalization": {
                            "kind": norm["default"],
                            "range": norm["range"],
                            "min_names": pre["min_eligible_names_per_date"],
                        },
                        "universe_id": universe_id,
                        "features_code_version": FEATURES_CODE_VERSION,
                    },
                )
            )
        defs.append(
            ModelDef(
                MARKET_MODEL_ID,
                h,
                "market_return",
                {
                    "model_id": MARKET_MODEL_ID,
                    "kind": "market_return",
                    "definition": "media expansiva de y_med con label_end_date <= t (ADR 0029)",
                    "decision_date_sampling": hz.sampling[h],
                    "min_names_per_date": pre["min_eligible_names_per_date"],
                    "universe_id": universe_id,
                    "features_code_version": FEATURES_CODE_VERSION,
                },
            )
        )
    return defs


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def model_dir(models_dir: Path, universe_id: str, d: ModelDef) -> Path:
    return (
        models_dir / universe_id / f"h{d.horizon_days}" / "baselines" / d.model_id / d.model_version
    )


def register_baseline(
    models_dir: Path,
    universe_id: str,
    d: ModelDef,
    *,
    commit: str | None = None,
    now: dt.datetime | None = None,
) -> Path:
    """Escribe ``metadata.json`` si la versión no existe; si existe, no la toca."""
    out = model_dir(models_dir, universe_id, d)
    path = out / "metadata.json"
    if path.exists():
        return path
    meta = {
        "model_id": d.model_id,
        "model_version": d.model_version,
        "model_type": "rule",
        "role": "baseline",
        "status": "baseline",  # nunca champion: no hay entrenamiento (docs/mlops.md)
        "universe_id": universe_id,
        "horizon_days": d.horizon_days,
        "prediction_kind": d.kind,
        "created_at": (now or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds"),
        "features": list(d.definition.get("inputs", {})),
        "definition": d.definition,
        "config_hash": d.config_hash,
        "git_commit": commit if commit is not None else _git_commit(),
        "train_start": None,
        "train_end": None,
        "dataset_version": None,
        "data_hash": None,  # regla sin ajuste: el hash de datos va en cada predicción
        "metrics": None,
        "survivorship_label": SURVIVORSHIP_LABEL,
        "parent_version": None,
        "note": "Regla sin parámetros ajustados; las predicciones guardan snapshot_id y data_hash.",
    }
    out.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.part")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf8")
    tmp.rename(path)
    return path
