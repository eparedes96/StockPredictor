"""Carga y comprobación de las cantidades pre-registradas (ADR 0020 y 0038).

CV-8 y posteriores llaman a ``load_signed`` antes de entrenar: si el archivo no está firmado o
alguna cantidad requerida es ``null``, falla en lugar de seguir con valores provisionales.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs"

# Cantidades que usan CV-5 a CV-10. Las de fundamentales (max_staleness_days, etc.) quedan fuera.
REQUIRED_KEYS: tuple[str, ...] = (
    "effect_of_interest_rankic",
    "embargo_sessions",
    "min_train_years",
    "min_test_years",
    "step_months",
    "final_test_years",
    "min_eligible_names_per_date",
    "min_names_per_date_rankic",
    "window_min_coverage",
    "viable_min_windows",
    "exploratory_min_windows",
    "vertical_cut",
)
REQUIRED_VERTICAL_KEYS: tuple[str, ...] = (
    "primary_metric",
    "candidates",
    "max_config_hashes_per_horizon",
    "confirmatory_comparisons",
    "baselines",
    "costs",
    "liquidity",
)


class PreregistrationError(RuntimeError):
    pass


def _null_paths(node: Any, prefix: str = "") -> list[str]:
    if node is None:
        return [prefix]
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in _null_paths(v, f"{prefix}.{k}".lstrip("."))]
    return []


def load_signed(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    """Devuelve ``preregistered.yaml`` si está firmado y sin ``null`` en lo requerido."""
    pre: dict[str, Any] = yaml.safe_load(
        (config_dir / "preregistered.yaml").read_text(encoding="utf8")
    )
    if pre.get("status") != "signed":
        raise PreregistrationError("preregistered.yaml no está firmado (status != signed)")
    missing = [k for k in REQUIRED_KEYS if pre.get(k) is None]
    vc = pre.get("vertical_cut") or {}
    missing += [f"vertical_cut.{k}" for k in REQUIRED_VERTICAL_KEYS if vc.get(k) is None]
    for key in ("vertical_cut",):
        missing += [p for p in _null_paths(pre.get(key), key)]
    if missing:
        raise PreregistrationError(f"cantidades sin valor: {sorted(set(missing))}")
    return pre
