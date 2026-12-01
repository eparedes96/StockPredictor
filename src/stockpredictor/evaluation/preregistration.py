"""Carga y comprobación de las cantidades pre-registradas (ADR 0020 y 0038).

CV-8 y posteriores llaman a ``load_signed`` antes de entrenar: si el archivo no está firmado o
alguna cantidad requerida es ``null``, falla en lugar de seguir con valores provisionales.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from stockpredictor import horizons as horizons_cfg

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


# Cantidades que usan FS-5 y MH-4 (ADR 0051). Todas deben existir y no ser null.
REQUIRED_PHASE2_KEYS: tuple[str, ...] = (
    "iteration_budget",
    "horizons",
    "reference",
    "candidates",
    "candidate_settings",
    "fundamentals",
    "availability",
    "trial_budget",
    "multiplicity",
    "primary_metric",
    "success_criterion",
    "stops",
    "frozen_after_first_metric",
)


def load_phase2(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    """Devuelve el bloque ``phase2_signal`` si el archivo está firmado y es coherente.

    Falla si falta una cantidad, si hay un ``null`` o si el presupuesto de hashes acumulado
    (gastado + planificado) supera el techo por horizonte confirmatorio (ADR 0050 y 0051).
    """
    pre = load_signed(config_dir)
    block = pre.get("phase2_signal")
    if not isinstance(block, dict):
        raise PreregistrationError("falta el bloque phase2_signal (fase 2 sin firmar)")
    missing = [f"phase2_signal.{k}" for k in REQUIRED_PHASE2_KEYS if block.get(k) is None]
    missing += _null_paths(block, "phase2_signal")
    if missing:
        raise PreregistrationError(f"cantidades sin valor: {sorted(set(missing))}")
    budget = block["trial_budget"]
    cap = budget["max_config_hashes_total_confirmatory"]
    for h in block["horizons"]["confirmatory_days"]:
        total = budget["spent_before_phase2"][h] + sum(budget["planned"].values())
        if total > cap:
            raise PreregistrationError(
                f"presupuesto de hashes h{h}: gastado + planificado = {total} > techo {cap}"
            )
    roles = block["horizons"]
    days = [*roles["confirmatory_days"], *roles["exploratory_days"], *roles["descriptive_days"]]
    if len(days) != len(set(days)):
        raise PreregistrationError("un horizonte aparece en más de un rol")
    hz = horizons_cfg.load(config_dir)  # horizons.yaml debe repetir los roles firmados (MH-1)
    for role, got in (
        ("confirmatory", hz.confirmatory),
        ("exploratory", hz.exploratory),
        ("descriptive", hz.descriptive),
    ):
        if list(got) != [int(d) for d in roles[f"{role}_days"]]:
            raise PreregistrationError(
                f"horizons.yaml ({role}: {list(got)}) no coincide con phase2_signal.horizons"
            )
    if hz.primary != int(roles["primary_confirmatory_days"]):
        raise PreregistrationError("el horizonte primario de horizons.yaml no es el firmado")
    return block
