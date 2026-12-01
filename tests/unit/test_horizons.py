"""MH-1: horizontes con rol como configuración (ADR 0050). Sin N fijo en el código."""

from __future__ import annotations

import ast
import datetime as dt
import shutil
from pathlib import Path

import polars as pl
import pytest
import yaml

from cv8_helpers import make_inputs, run, small_config
from stockpredictor import horizons as hz
from stockpredictor.inference import baselines as ib
from stockpredictor.registry import models as reg
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic

SRC = Path(hz.__file__).parent
FORBIDDEN = {90, 365, 1500}
# (archivo relativo a src/stockpredictor, línea de contexto): números que no son horizontes.
ALLOWED = {("testing/synthetic.py", 1500)}  # n_sessions por defecto de los datos sintéticos


def test_roles_and_sampling_in_repo_config() -> None:
    h = hz.load()
    assert h.confirmatory == (90, 365) and h.primary == 90
    assert h.exploratory == (30, 182) and h.descriptive == (1500,)
    assert h.modelable == (30, 90, 182, 365) and h.archived == (30, 90, 182, 365)
    # El muestreo de los horizontes del corte vertical no cambia (ADR 0026): mismas definiciones.
    assert h.sampling[90] == "weekly" and h.sampling[365] == "monthly"
    assert h.sampling[30] == "weekly" and h.sampling[182] == "monthly"
    assert h.max_modelable == 365


def _cfg(tmp_path: Path, mutate) -> Path:
    d = tmp_path / "configs"
    shutil.copytree(hz.CONFIG_DIR, d)
    raw = yaml.safe_load((d / "horizons.yaml").read_text(encoding="utf8"))
    mutate(raw)
    (d / "horizons.yaml").write_text(yaml.safe_dump(raw), encoding="utf8")
    return d


@pytest.mark.parametrize(
    "mutate,match",
    [
        (lambda r: r["horizons"][30].update(role="otro"), "rol"),
        (lambda r: r["horizons"][30].update(decision_date_sampling="daily"), "muestreo"),
        (lambda r: r["horizons"][90].pop("primary"), "primary"),
        (lambda r: r["horizons"][182].update(primary=True), "primary"),
        (lambda r: r["horizons"][1500].update(archive_baselines=True), "descriptivo"),
    ],
)
def test_invalid_config_is_rejected(tmp_path: Path, mutate, match) -> None:
    with pytest.raises(hz.HorizonConfigError, match=match):
        hz.load(_cfg(tmp_path, mutate))


def test_archive_horizons_follow_config_not_code(tmp_path: Path) -> None:
    """Añadir un horizonte es editar el YAML: archivo y registro lo recogen sin tocar código."""

    def add45(r):
        r["horizons"][45] = {
            "role": "exploratory", "decision_date_sampling": "weekly", "archive_baselines": True,
        }  # fmt: skip

    d = _cfg(tmp_path, add45)
    s = ib.Settings.load(d)
    assert s.horizons == (30, 45, 90, 182, 365) and s.sampling[45] == "weekly"
    defs = reg.baseline_definitions(list(s.horizons), config_dir=d)
    assert {x.horizon_days for x in defs} == set(s.horizons)


def test_existing_model_versions_do_not_change_with_new_horizons() -> None:
    """Las versiones ya archivadas de h90/h365 no cambian al añadir h30/h182 (mismos hashes)."""
    base = {
        (x.model_id, x.horizon_days): x.model_version for x in reg.baseline_definitions([90, 365])
    }
    more = {
        (x.model_id, x.horizon_days): x.model_version
        for x in reg.baseline_definitions([30, 90, 182, 365])
    }
    assert {k: more[k] for k in base} == base
    # La versión depende de la regla (muestreo en el mercado), no del N.
    assert more[(reg.MARKET_MODEL_ID, 30)] == more[(reg.MARKET_MODEL_ID, 90)]
    assert more[(reg.MARKET_MODEL_ID, 182)] == more[(reg.MARKET_MODEL_ID, 365)]


def test_no_hardcoded_horizon_outside_configs() -> None:
    """Regla 5: ningún 90, 365 ni 1500 como constante numérica en src/ (los lee horizons.yaml)."""
    bad: list[str] = []
    for p in SRC.rglob("*.py"):
        rel = p.relative_to(SRC).as_posix()
        for n in ast.walk(ast.parse(p.read_text(encoding="utf8"))):
            if (
                isinstance(n, ast.Constant)
                and type(n.value) is int
                and n.value in FORBIDDEN
                and (rel, n.value) not in ALLOWED
            ):
                bad.append(f"{rel}:{n.lineno} = {n.value}")
    assert not bad, "horizonte fijado fuera de configs/: " + ", ".join(bad)


def test_synthetic_horizon_runs_dataset_folds_and_evaluation(tmp_path: Path) -> None:
    """Un horizonte que no existe en ningún sitio (45) recorre dataset, folds y evaluación."""
    ds, inter = make_inputs(tmp_path, signal=0.0, h=45)
    cfg = small_config(tmp_path)
    out = run(tmp_path, ds, inter, cfg, h=45)
    res = yaml.safe_load((out / "run.json").read_text(encoding="utf8"))
    assert res["meta"]["horizon_days"] == 45
    assert (out / "predictions.parquet").exists() or any(out.glob("*.parquet"))
    pred = pl.read_parquet(next(out.glob("predictions*.parquet")))
    assert pred.height > 0 and pred["date"].max() <= dt.date(2100, 1, 1)


def test_synthetic_prices_independent_of_horizons() -> None:
    assert make_synthetic(SyntheticSpec(n_companies=3, n_sessions=40)).prices.height > 0
