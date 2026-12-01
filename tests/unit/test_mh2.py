from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import polars as pl

from stockpredictor.evaluation import mh2

P1_0 = Path(__file__).resolve().parents[2] / "docs" / "informes" / "p1_0"


def test_params_cover_four_horizons() -> None:
    p = mh2.params(10, 1)
    assert p.horizons == (30, 90, 182, 365)
    assert p.frequency[182] == "monthly" and p.frequency[30] == "weekly"


def _res(shift: float) -> SimpleNamespace:
    sig = pl.read_csv(P1_0 / "rankic_mde.csv").with_columns(pl.col("mde_t") + shift)
    return SimpleNamespace(signals=sig, n_eff=pl.read_csv(P1_0 / "n_eff.csv"))


def test_reproduction_ok_and_detects_drift() -> None:
    assert mh2.reproduction(_res(0.0), P1_0)["ok"].all()  # type: ignore[arg-type]
    assert not mh2.reproduction(_res(1e-3), P1_0)["ok"].all()  # type: ignore[arg-type]
