"""Registro de accesos al test final y deflactor por hashes (CV-6, ADR 0021, 0042).

El test final no se abre en el corte vertical: :func:`register_test_access` falla salvo que el
llamador pase ``allowed=True``, y un candidato (hash) solo toca el test una vez por universo y
horizonte. El p-valor reportado se deflacta por Bonferroni sobre el número de hashes distintos
que han tocado el test.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

COLUMNS = (
    "date",
    "candidate_hash",
    "universe_id",
    "horizon_days",
    "requested_by",
    "reason",
    "result_ref",
    "notes",
)
DEFAULT_LOG = Path(__file__).resolve().parents[3] / "experiments" / "test_access_log.csv"


class FinalTestClosed(RuntimeError):
    """Se intentó abrir el test final sin autorización."""


class TestAlreadyQueried(RuntimeError):  # noqa: N818
    """El candidato ya consultó el test (una consulta por candidato)."""

    __test__ = False  # que pytest no lo tome por clase de test


def read_log(path: Path = DEFAULT_LOG) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf8", newline="") as fh:
        return list(csv.DictReader(fh))


def n_hashes(path: Path = DEFAULT_LOG) -> int:
    """Número de hashes de candidato distintos que han tocado el test."""
    return len({r["candidate_hash"] for r in read_log(path)})


def final_test_allowed(preregistered: dict[str, object]) -> bool:
    """``True`` solo si el pre-registro del corte vertical admite abrir el test final."""
    vc: dict[str, object] = preregistered.get("vertical_cut") or {}  # type: ignore[assignment]
    return bool(vc.get("final_test_opened_in_vertical_cut", False))


def register_test_access(
    *,
    candidate_hash: str,
    universe_id: str,
    horizon_days: int,
    requested_by: str,
    reason: str,
    allowed: bool,
    result_ref: str = "",
    notes: str = "",
    path: Path = DEFAULT_LOG,
    today: dt.date | None = None,
) -> int:
    """Anota una consulta al test y devuelve el recuento de hashes tras ella."""
    if not allowed:
        raise FinalTestClosed("el test final no se abre en el corte vertical (ADR 0037/0038)")
    for r in read_log(path):
        if (
            r["candidate_hash"] == candidate_hash
            and r["universe_id"] == universe_id
            and r["horizon_days"] == str(horizon_days)
        ):
            raise TestAlreadyQueried(f"{candidate_hash} ya consultó el test")
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(
            {
                "date": (today or dt.date.today()).isoformat(),
                "candidate_hash": candidate_hash,
                "universe_id": universe_id,
                "horizon_days": horizon_days,
                "requested_by": requested_by,
                "reason": reason,
                "result_ref": result_ref,
                "notes": notes,
            }
        )
    return n_hashes(path)


def bonferroni(p_value: float, n_hashes_touching: int) -> float:
    """P-valor deflactado: ``min(1, p x max(1, n_hashes))`` (ADR 0021)."""
    return min(1.0, p_value * max(1, n_hashes_touching))
