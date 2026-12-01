# ruff: noqa: E501
"""MH-4: un modelo de precio (``ridge_price``) por horizonte, con control estricto de hashes.

Reutiliza la configuración y el código de FS-5 (``fs5.candidate_config``, ``tr.walk_forward_predict``),
así que a h90 y h365 el hash es el ya gastado en FS-5 y **no consume presupuesto**. A los
horizontes confirmatorios MH-4 no puede gastar hashes nuevos (los que quedan están reservados a
CO-2, ADR 0050); a los exploratorios (h30, h182) gasta uno cada uno dentro del techo exploratorio.
No abre el test final. Todo resultado lleva "con sesgo de supervivencia".
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import yaml

from stockpredictor import horizons as horizons_cfg
from stockpredictor.dataset import fundamentals as dfu
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_phase2, load_signed
from stockpredictor.training import folds as fo
from stockpredictor.training import fs5
from stockpredictor.training import run as tr

CODE_VERSION = "mh4.1"
CANDIDATE = "ridge_price"


class Mh4Error(RuntimeError):
    pass


def plan_hash(
    dataset_dir: Path, interim_dir: Path, horizon: int, universe: str, config_dir: Path
) -> dict[str, Any]:
    """Hash del candidato en el horizonte y si es nuevo para el libro de trials (sin entrenar)."""
    block, pre = load_phase2(config_dir), load_signed(config_dir)
    val = yaml.safe_load((config_dir / "validation.yaml").read_text(encoding="utf8"))
    inputs = tr.load_inputs(dataset_dir, interim_dir)
    _, fmeta = dfu.read_table(dataset_dir)
    cfg = fs5.candidate_config(
        block,
        pre,
        val,
        horizon,
        inputs.manifest["dataset_hash"],
        fmeta["sha256"],
        universe,
        CANDIDATE,
    )
    return {
        "horizon": horizon,
        "config": cfg,
        "hash": tr.config_hash(cfg),
        "dataset_hash": inputs.manifest["dataset_hash"],
    }


def budget_check(
    plans: list[dict[str, Any]], ledger: Path, universe: str, config_dir: Path
) -> list[dict[str, Any]]:
    """Cuenta hashes nuevos por horizonte y falla si MH-4 gastaría uno confirmatorio o pasaría el techo."""
    hz = horizons_cfg.load(config_dir)
    tb = load_phase2(config_dir)["trial_budget"]
    rows = tr.read_trials(ledger)
    out = []
    for p in plans:
        h = p["horizon"]
        at = {
            r["config_hash"]
            for r in rows
            if r["universe_id"] == universe and int(r["horizon_days"]) == h
        }
        role = hz.spec(h).role
        cap = int(
            tb[
                "max_config_hashes_total_confirmatory"
                if role == "confirmatory"
                else "max_config_hashes_total_exploratory"
            ]
        )
        new = p["hash"] not in at
        if new and role == "confirmatory":
            raise tr.TrialBudgetExceeded(
                f"h{h} (confirmatorio): el hash {p['hash']} es nuevo; MH-4 no gasta hashes confirmatorios (reservados a CO-2, ADR 0050)"
            )
        if new and len(at) >= cap:
            raise tr.TrialBudgetExceeded(f"h{h}: {len(at)} hashes de {cap}; uno nuevo exige ADR")
        out.append(
            {
                "horizon": h,
                "role": role,
                "hash": p["hash"],
                "new": new,
                "spent": len(at),
                "cap": cap,
            }
        )
    return out


def run_horizon(
    dataset_dir: Path, interim_dir: Path, experiments_dir: Path, horizon: int,
    universe: str = "ibex35", config_dir: Path = CONFIG_DIR, now: dt.date | None = None,
) -> Path:  # fmt: skip
    pre = load_signed(config_dir)
    val = yaml.safe_load((config_dir / "validation.yaml").read_text(encoding="utf8"))
    if val.get("reserved_calendar", {}).get("opened"):
        raise RuntimeError("el test final figura como abierto: MH-4 no entrena en ese estado")
    p = plan_hash(dataset_dir, interim_dir, horizon, universe, config_dir)
    ledger = experiments_dir / "trials_log.csv"
    (chk,) = budget_check([p], ledger, universe, config_dir)
    inputs = tr.load_inputs(dataset_dir, interim_dir)
    if inputs.manifest["horizon_days"] != horizon:
        raise tr.InputMismatch("el dataset no es del horizonte pedido")
    ftab, fmeta = dfu.read_table(dataset_dir)
    keys = list(dfu.KEYS)
    df = inputs.df.join(ftab, on=keys, how="left", validate="1:1")
    df = df.join(tr.market_component(df), on="date", how="left")
    now = now or dt.datetime.now(dt.UTC).date()
    cfg = p["config"]
    run_dir = experiments_dir / f"mh4_{universe}_h{horizon}_{p['hash'][:8]}"
    tr.register_trial(
        ledger,
        {
            "date": now.isoformat(), "universe_id": universe, "horizon_days": horizon,
            "config_hash": p["hash"], "candidate_id": CANDIDATE, "ablation": "",
            "dataset_hash": cfg["dataset_hash"], "git_commit": tr._git_commit() or "",
            "run_dir": run_dir.name,
        },
        chk["cap"],
    )  # fmt: skip
    params = fo.FoldParams.from_config(pre, val)
    plan = fo.walk_forward_splits(inputs.decisions, inputs.sessions, params)
    rows = df.filter(tr.row_mask(None))
    panel, rec = tr.walk_forward_predict(
        rows, plan, tuple(cfg["features"]), cfg["alpha_grid"], False, int(pre["min_names_per_date_rankic"])
    )  # fmt: skip
    panel = panel.sort(*keys)
    ptab = fo.plan_table(plan, horizon)
    meta = {
        "universe": universe, "horizon_days": horizon, "role": chk["role"], "date": now.isoformat(),
        "dataset_hash": p["dataset_hash"], "interim_hash": inputs.manifest["interim_hash"],
        "config_hash": p["hash"], "hash_was_new": chk["new"], "trials_before_run": chk["spent"],
        "trial_cap": chk["cap"], "git_commit": tr._git_commit(), "n_folds": len(plan.folds),
        "n_eff_by_fold": ptab["n_eff"].to_list(), "n_test_rows": panel.height,
        "final_test_opened": False, "survivorship_bias": True, "code_version": CODE_VERSION,
    }  # fmt: skip
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(
        json.dumps(
            tr._clean({"meta": meta, "config": cfg, "folds": rec}), indent=2, sort_keys=True
        ),
        encoding="utf8",
    )
    panel.rename({"pred_cs": f"pred_{CANDIDATE}"}).select(
        *keys,
        "fold",
        f"pred_{CANDIDATE}",
        *tr.BASELINES,
        "market",
        "y",
        "y_cs",
        "entry_date",
        "label_end_date",
    ).write_parquet(run_dir / "predictions.parquet")
    return run_dir
