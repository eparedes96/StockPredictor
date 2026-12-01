"""Horizontes con rol, leídos de ``configs/horizons.yaml`` (MH-1, ADR 0050).

Única puerta de entrada a la configuración de horizontes: el resto del código pregunta por rol,
muestreo o archivo, nunca fija un N a mano (CLAUDE.md, regla 5 y "nada fija N a mano").
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs"
ROLES = ("confirmatory", "exploratory", "descriptive")
SAMPLING = ("weekly", "monthly")


class HorizonConfigError(ValueError):
    """``horizons.yaml`` incoherente: no se sigue con una configuración ambigua."""


@dataclass(frozen=True)
class HorizonSpec:
    days: int
    role: str
    sampling: str
    archive_baselines: bool
    primary: bool = False


@dataclass(frozen=True)
class Horizons:
    specs: tuple[HorizonSpec, ...]  # ordenadas por días

    def _days(self, pred: Any) -> tuple[int, ...]:
        return tuple(s.days for s in self.specs if pred(s))

    def spec(self, days: int) -> HorizonSpec:
        for s in self.specs:
            if s.days == days:
                return s
        raise KeyError(f"horizonte {days} no definido en horizons.yaml ({self.all_days})")

    @property
    def all_days(self) -> tuple[int, ...]:
        return self._days(lambda s: True)

    @property
    def confirmatory(self) -> tuple[int, ...]:
        return self._days(lambda s: s.role == "confirmatory")

    @property
    def exploratory(self) -> tuple[int, ...]:
        return self._days(lambda s: s.role == "exploratory")

    @property
    def descriptive(self) -> tuple[int, ...]:
        return self._days(lambda s: s.role == "descriptive")

    @property
    def modelable(self) -> tuple[int, ...]:
        """Los que admiten dataset y entrenamiento (confirmatorios y exploratorios)."""
        return self._days(lambda s: s.role != "descriptive")

    @property
    def archived(self) -> tuple[int, ...]:
        """Los que archiva la tarea semanal de baselines."""
        return self._days(lambda s: s.archive_baselines)

    @property
    def primary(self) -> int:
        return next(s.days for s in self.specs if s.primary)

    @property
    def max_modelable(self) -> int:
        """Horizonte máximo con modelo: dimensiona reserva global y fin de etiquetas."""
        return max(self.modelable)

    @property
    def sampling(self) -> dict[int, str]:
        return {s.days: s.sampling for s in self.specs}


def parse(raw: dict[str, Any]) -> Horizons:
    block = raw.get("horizons")
    if not isinstance(block, dict) or not block:
        raise HorizonConfigError("falta el bloque `horizons` en horizons.yaml")
    specs: list[HorizonSpec] = []
    for key, v in block.items():
        days = int(key)
        if days <= 0:
            raise HorizonConfigError(f"horizonte no positivo: {days}")
        if v.get("role") not in ROLES:
            raise HorizonConfigError(f"h{days}: rol {v.get('role')!r} no válido ({ROLES})")
        if v.get("decision_date_sampling") not in SAMPLING:
            raise HorizonConfigError(f"h{days}: muestreo no válido ({SAMPLING})")
        specs.append(
            HorizonSpec(
                days=days,
                role=str(v["role"]),
                sampling=str(v["decision_date_sampling"]),
                archive_baselines=bool(v.get("archive_baselines", False)),
                primary=bool(v.get("primary", False)),
            )
        )
    specs.sort(key=lambda s: s.days)
    prim = [s for s in specs if s.primary]
    if len(prim) != 1 or prim[0].role != "confirmatory":
        raise HorizonConfigError("debe haber exactamente un horizonte `primary` y confirmatorio")
    if any(s.role == "descriptive" and s.archive_baselines for s in specs):
        raise HorizonConfigError("un horizonte descriptivo no se archiva (sin modelo ni MLOps)")
    return Horizons(tuple(specs))


def load(config_dir: Path = CONFIG_DIR) -> Horizons:
    raw = yaml.safe_load((config_dir / "horizons.yaml").read_text(encoding="utf8"))
    return parse(raw)
