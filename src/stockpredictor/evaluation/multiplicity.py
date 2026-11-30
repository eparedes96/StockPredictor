"""Corrección por pruebas múltiples de la familia confirmatoria (ADR 0051): Holm y deflación."""

from __future__ import annotations

import math
from collections.abc import Sequence


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """p ajustados de Holm-Bonferroni (control de la tasa de error por familia).

    Un p no finito se trata como 1 (no rechaza). Devuelve los ajustados en el orden de entrada.
    """
    m = len(p_values)
    p = [float(v) if math.isfinite(v) else 1.0 for v in p_values]
    order = sorted(range(m), key=lambda i: p[i])
    adj = [1.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p[i]))
        adj[i] = running
    return adj


def bonferroni_by_hashes(p: float, total_hashes: int) -> float:
    """Columna "robusta" (ADR 0051): p × número total de hashes del horizonte; no es el criterio."""
    return min(1.0, p * max(int(total_hashes), 1)) if math.isfinite(p) else 1.0
