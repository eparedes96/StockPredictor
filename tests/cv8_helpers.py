"""Ayudas compartidas de los tests de CV-8 (interim y dataset sintéticos en disco)."""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

import polars as pl
import yaml

from stockpredictor.dataset import assemble as asm
from stockpredictor.evaluation.preregistration import CONFIG_DIR
from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.interim import prices as ip
from stockpredictor.testing.synthetic import SyntheticSpec, make_synthetic, with_price_kinds
from stockpredictor.training import run as tr

FROM = dt.date(2000, 1, 1)


def small_config(tmp_path: Path, max_hashes: int = 6) -> Path:
    """Copia de ``configs/`` con train mínimo corto para series sintéticas (firmado igual)."""
    cfg = tmp_path / "configs"
    shutil.copytree(CONFIG_DIR, cfg)
    pre = yaml.safe_load((cfg / "preregistered.yaml").read_text(encoding="utf8"))
    pre.update(min_train_years=3, final_test_years=1)
    pre["vertical_cut"]["max_config_hashes_per_horizon"] = max_hashes
    (cfg / "preregistered.yaml").write_text(yaml.safe_dump(pre), encoding="utf8")
    return cfg


def make_inputs(tmp_path: Path, signal: float = 0.0, seed: int = 3, h: int = 90):
    """Escribe un interim mínimo y un dataset sintético; devuelve (dataset_dir, interim_dir)."""
    syn = make_synthetic(
        SyntheticSpec(n_companies=16, n_sessions=2600, seed=seed, signal_strength=signal)
    )
    px = with_price_kinds(syn.prices, {}, {"c01"}).with_columns(
        pl.when(pl.col("adj_close").is_not_null())
        .then(pl.lit("adj_only"))
        .otherwise(pl.lit("close_only"))
        .alias("price_quality"),
        pl.lit(False).alias("is_test_data"),
    )
    inter = tmp_path / "interim"
    inter.mkdir()
    px.write_parquet(inter / ip.PRICES_FILE)
    (inter / ip.MANIFEST_FILE).write_text(
        json.dumps(
            {
                "interim_hash": "synthetic-interim",
                "outputs": {ip.PRICES_FILE: {"sha256": sha256_file(inter / ip.PRICES_FILE)}},
            }
        ),
        encoding="utf8",
    )
    df = asm.assemble(px, syn.intervals, FROM, h, "weekly", 10)
    meta = {
        "universe": "synth",
        "horizon_days": h,
        "interim_hash": "synthetic-interim",
        "prices_sha256": sha256_file(inter / ip.PRICES_FILE),
        "config": {"prices_from": FROM.isoformat()},
    }
    out = asm.write_dataset(df, tmp_path / "datasets", meta)
    return out, inter


def run(tmp_path: Path, ds, inter, cfg, ablation=None, h=90, tag="a", **kw):
    return tr.run_train_eval(
        ds, inter, tmp_path / f"exp_{tag}", tmp_path / f"models_{tag}", h,
        ablation=ablation, universe="synth", n_perm=60, n_boot=100,
        config_dir=cfg, now=dt.date(2026, 11, 29), **kw,
    )  # fmt: skip
