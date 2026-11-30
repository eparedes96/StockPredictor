# ruff: noqa: E501
"""CO-2: ``ridge_price`` y baselines en el Mercado Continuo líquido (ADR 0061).

Mismo código y misma configuración que MH-4 (``fs5.candidate_config``, ``tr.walk_forward_predict``),
solo precio (FS-6, ADR 0059) y universo ``continuo`` (regla de liquidez del ADR 0053). Cambiar de
universo es un hash nuevo (ADR 0050), así que el presupuesto se cuenta **entre universos**: el
techo por horizonte confirmatorio (10) es acumulado y CO-2 no puede pasar de los hashes que
``trial_budget.planned.co2`` le reserva. No abre el test final. Todo resultado lleva "sesgo de
supervivencia reforzado".
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import yaml

from stockpredictor import horizons as horizons_cfg
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_phase2, load_signed
from stockpredictor.training import folds as fo
from stockpredictor.training import fs5
from stockpredictor.training import run as tr

CODE_VERSION = "co2.1"
CANDIDATE = "ridge_price"
PRICE_ONLY = "none:price_only"  # no hay tabla de fundamentales en este dataset (FS-6)
KEYS = ["company_id", "date"]


def plan_hash(
    dataset_dir: Path, interim_dir: Path, horizon: int, universe: str, config_dir: Path = CONFIG_DIR
) -> dict[str, Any]:
    block, pre = load_phase2(config_dir), load_signed(config_dir)
    val = yaml.safe_load((config_dir / "validation.yaml").read_text(encoding="utf8"))
    inputs = tr.load_inputs(dataset_dir, interim_dir)
    cfg = fs5.candidate_config(
        block, pre, val, horizon, inputs.manifest["dataset_hash"], PRICE_ONLY, universe, CANDIDATE
    )
    return {
        "horizon": horizon, "config": cfg, "hash": tr.config_hash(cfg),
        "dataset_hash": inputs.manifest["dataset_hash"],
    }  # fmt: skip


def budget_check(
    plans: list[dict[str, Any]], ledger: Path, config_dir: Path = CONFIG_DIR
) -> list[dict[str, Any]]:
    """Hashes acumulados por horizonte **entre universos** y control del techo y de lo reservado a CO-2."""
    hz = horizons_cfg.load(config_dir)
    tb = load_phase2(config_dir)["trial_budget"]
    rows = tr.read_trials(ledger)
    out = []
    for p in plans:
        h = p["horizon"]
        at = {r["config_hash"] for r in rows if int(r["horizon_days"]) == h}
        mine = {
            r["config_hash"] for r in rows
            if int(r["horizon_days"]) == h and r["run_dir"].startswith("co2_")
        }  # fmt: skip
        role = hz.spec(h).role
        conf = role == "confirmatory"
        cap = int(tb["max_config_hashes_total_" + ("confirmatory" if conf else "exploratory")])
        new = p["hash"] not in at
        if new and len(at) >= cap:
            raise tr.TrialBudgetExceeded(f"h{h}: {len(at)} hashes de {cap}; uno nuevo exige ADR")
        if new and conf and len(mine) >= int(tb["planned"]["co2"]):
            raise tr.TrialBudgetExceeded(
                f"h{h}: CO-2 ya gastó los {len(mine)} hashes que tiene reservados"
            )
        out.append(
            {"horizon": h, "role": role, "hash": p["hash"], "new": new, "spent": len(at), "cap": cap}
        )  # fmt: skip
    return out


def run_horizon(
    dataset_dir: Path, interim_dir: Path, experiments_dir: Path, horizon: int,
    universe: str = "continuo", config_dir: Path = CONFIG_DIR, now: dt.date | None = None,
) -> Path:  # fmt: skip
    pre = load_signed(config_dir)
    val = yaml.safe_load((config_dir / "validation.yaml").read_text(encoding="utf8"))
    if val.get("reserved_calendar", {}).get("opened"):
        raise RuntimeError("el test final figura como abierto: CO-2 no entrena en ese estado")
    p = plan_hash(dataset_dir, interim_dir, horizon, universe, config_dir)
    ledger = experiments_dir / "trials_log.csv"
    (chk,) = budget_check([p], ledger, config_dir)
    inputs = tr.load_inputs(dataset_dir, interim_dir)
    if inputs.manifest["horizon_days"] != horizon or inputs.manifest["universe"] != universe:
        raise tr.InputMismatch("el dataset no es del horizonte o del universo pedidos")
    df = inputs.df.join(tr.market_component(inputs.df), on="date", how="left")
    now = now or dt.datetime.now(dt.UTC).date()
    cfg = p["config"]
    run_dir = experiments_dir / f"co2_{universe}_h{horizon}_{p['hash'][:8]}"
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
    panel = panel.sort(*KEYS)
    ptab = fo.plan_table(plan, horizon)
    meta = {
        "universe": universe, "horizon_days": horizon, "role": chk["role"], "date": now.isoformat(),
        "dataset_hash": p["dataset_hash"], "interim_hash": inputs.manifest["interim_hash"],
        "eligible_sha256": inputs.manifest.get("eligible_sha256"),
        "config_hash": p["hash"], "hash_was_new": chk["new"], "trials_before_run": chk["spent"],
        "trial_cap": chk["cap"], "git_commit": tr._git_commit(), "n_folds": len(plan.folds),
        "n_eff_by_fold": ptab["n_eff"].to_list(), "n_test_rows": panel.height,
        "final_test_opened": False, "survivorship_bias": True,
        "survivorship_label": "sesgo de supervivencia reforzado", "code_version": CODE_VERSION,
    }  # fmt: skip
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(
        json.dumps(
            tr._clean({"meta": meta, "config": cfg, "folds": rec}), indent=2, sort_keys=True
        ),
        encoding="utf8",
    )
    panel.rename({"pred_cs": f"pred_{CANDIDATE}"}).select(
        *KEYS, "fold", f"pred_{CANDIDATE}", *tr.BASELINES, "market", "y", "y_cs",
        "entry_date", "label_end_date",
    ).write_parquet(run_dir / "predictions.parquet")  # fmt: skip
    return run_dir
