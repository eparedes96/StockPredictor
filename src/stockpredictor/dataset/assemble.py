"""Dataset versionado ``(empresa, fecha de decisión)`` del corte vertical (CV-5, ADR 0043).

Une, sin lógica propia de alineación, las piezas ya construidas: esqueleto y target de
``transform/`` (CV-2), técnicas y baselines de ``features/`` (CV-3) y rango transversal de
``transform/normalize`` (ADR 0024). Aquí solo se filtra, se une por ``(company_id, si)``, se
calculan máscaras y se versiona.

* Fechas de decisión: última sesión de cada semana (h90) o mes (h365) del calendario de la
  cotización (ADR 0026), nunca fechas inventadas.
* Filas: miembros del índice en ``t`` (``valid_from <= t < valid_to``), incluidas las que aún no
  tienen etiqueta (``label_available = False``) para que inferencia y entrenamiento compartan fila.
* Máscaras (todas causales salvo ``label_available``/``y_cs``, que dependen del futuro por diseño y
  solo filtran filas de entrenamiento):
  ``has_all_features``; ``n_eligible`` = filas de la fecha con target válido y las ocho técnicas;
  ``date_ok = n_eligible >= min_eligible_names_per_date``;
  ``usable = label_available & y_cs & has_all_features & date_ok``;
  ``usable_adj_only = usable & ~target_close_only``.
* Hash de contenido: sha256 del contenido canónico (filas ordenadas, flotantes a 10 cifras
  significativas para absorber ruido de última cifra entre plataformas). Cambiar una fila, el paso
  de muestreo o un parámetro cambia el hash; reconstruir con las mismas entradas, no.
* Un dataset con ``is_test_data`` no se ensambla como real (regla 9 de CLAUDE.md).

Todo dataset está "con sesgo de supervivencia" (``docs/limitaciones.md``): lo declara el manifiesto.
Solo polars.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.features import baselines, technical
from stockpredictor.quality import dataset_schemas as ds
from stockpredictor.transform import target
from stockpredictor.transform.normalize import rank_normalize
from stockpredictor.transform.panel import FREQUENCIES, build_skeleton, sessions_table

CODE_VERSION = "cv5.1"
DATASET_FILE = "dataset.parquet"
MANIFEST_FILE = "manifest.json"
SIG_FIGS = 10
FEATS = technical.TECHNICAL_FEATURES
EXTRA_SIGNALS = ds.BASELINE_COLUMNS  # reversal_1m, low_vol_60 (momentum_12_1 es una técnica)
FREQUENCY_CHOICES = (*sorted(FREQUENCIES), "daily")  # daily: solo pruebas e inferencia

OUTPUT_COLUMNS = (
    *ds.FEATURE_COLUMNS,
    *[c for c in ds.TARGET_COLUMNS if c not in ds.FEATURE_COLUMNS],
)


class DatasetError(RuntimeError):
    """Entradas no aptas para ensamblar un dataset real."""


def assemble(
    prices: pl.DataFrame,
    intervals: pl.DataFrame,
    prices_from: dt.date,
    horizon_days: int,
    frequency: str,
    min_eligible: int,
    events: pl.DataFrame | None = None,
    exit_events: pl.DataFrame | None = None,
    allow_test_data: bool = False,
    registry: dict[str, dict[str, Any]] | None = None,
    coverage: float | None = None,
) -> pl.DataFrame:
    """Ensambla el dataset de un horizonte.

    ``prices``: ``prices_daily`` del interim (con ``price_quality``; ``is_test_data`` opcional).
    ``intervals``: ``company_id, valid_from, valid_to``. ``events``: ``price_adjustment_events``.
    """
    if frequency not in FREQUENCY_CHOICES:
        raise ValueError(f"frecuencia desconocida: {frequency}")
    if "is_test_data" in prices.columns and prices["is_test_data"].any() and not allow_test_data:
        raise DatasetError("hay filas is_test_data: no se ensambla como dataset real")
    px = prices.filter(pl.col("date") >= prices_from)
    ptab = target.price_table(px)
    sessions = sessions_table(ptab)
    adj = px.select(
        "company_id",
        "date",
        pl.when(pl.col("adj_close") > 0)
        .then(pl.col("adj_close"))
        .otherwise(None)
        .alias("adj_close"),
    )
    tech = technical.feature_table(adj, sessions, registry=registry, coverage=coverage)
    base = baselines.baseline_signals(tech).select("company_id", "si", *EXTRA_SIGNALS)
    feats = tech.join(base, on=["company_id", "si"], how="left")
    freq = None if frequency == "daily" else frequency
    skel = build_skeleton(sessions, intervals, horizon_days, freq).filter(pl.col("in_universe"))
    tgt = target.compute_target(skel, ptab, events, exit_events, min_names=min_eligible).drop(
        "in_universe"
    )
    quality = px.select("company_id", "date", "price_quality")
    keep = ["company_id", "si", *FEATS, *EXTRA_SIGNALS]
    df = (
        tgt.join(feats.select(keep), on=["company_id", "si"], how="left")
        .join(quality, on=["company_id", "date"], how="left")
        .with_columns(pl.col("price_quality").fill_null("no_price"))
    )
    ranked = rank_normalize(
        df.select("company_id", "date", *FEATS), FEATS, "date", min_names=min_eligible
    ).rename({f: f"{f}_rank" for f in FEATS})
    df = df.join(ranked, on=["company_id", "date"], how="left")
    all_feats = pl.all_horizontal([pl.col(f).is_not_null() for f in FEATS])
    df = df.with_columns(has_all_features=all_feats)
    n_el = (
        (pl.col("y").is_not_null() & pl.col("has_all_features")).sum().over("date").cast(pl.UInt32)
    )
    df = df.with_columns(n_eligible=n_el).with_columns(date_ok=pl.col("n_eligible") >= min_eligible)
    usable = (
        pl.col("label_available")
        & pl.col("y_cs").is_not_null()
        & pl.col("has_all_features")
        & pl.col("date_ok")
    )
    df = df.with_columns(usable=usable).with_columns(
        usable_adj_only=pl.col("usable") & ~pl.col("target_close_only").fill_null(False)
    )
    df = df.select(OUTPUT_COLUMNS).sort("date", "company_id")
    ds.validate_dataset(df)
    return df


def content_hash(df: pl.DataFrame) -> str:
    """sha256 del contenido canónico (orden de filas y columnas fijo; flotantes a 10 cifras)."""
    d = df.select(OUTPUT_COLUMNS).sort("date", "company_id")
    exprs = []
    for name, dtype in d.schema.items():
        c = pl.col(name)
        if dtype.is_float():
            c = c.round_sig_figs(SIG_FIGS)
        exprs.append(c.cast(pl.String).fill_null("\x00").alias(name))
    h = hashlib.sha256()
    h.update("|".join(OUTPUT_COLUMNS).encode())
    s = d.select(exprs).select(pl.concat_str(pl.all(), separator="\x1f").alias("row"))["row"]
    for i in range(0, s.len(), 50_000):
        h.update(("\n".join(s[i : i + 50_000].to_list()) + "\n").encode())
    return h.hexdigest()


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def write_dataset(
    df: pl.DataFrame,
    out_root: Path,
    meta: dict[str, Any],
    report_md: str | None = None,
) -> Path:
    """Escribe ``<out_root>/<hash[:16]>/`` (atómico) y devuelve su ruta.

    ``meta`` aporta las entradas (interim_hash, sha256 de precios, configuración, horizonte...).
    """
    h = content_hash(df)
    final = out_root / h[:16]
    tmp = out_root / f".{h[:16]}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    df.write_parquet(tmp / DATASET_FILE)
    if report_md is not None:
        (tmp / "informe.md").write_text(report_md, encoding="utf8")
    manifest = {
        "dataset_hash": h,
        "code_version": CODE_VERSION,
        "schema_version": ds.DATASET_SCHEMA_VERSION,
        **meta,
        "rows": df.height,
        "usable_rows": int(df["usable"].sum()),
        "decision_dates": df["date"].n_unique(),
        "first_date": df["date"].min(),
        "last_date": df["date"].max(),
        "columns": list(df.columns),
        "outputs": {DATASET_FILE: {"sha256": sha256_file(tmp / DATASET_FILE)}},
        "survivorship_bias": True,  # etiqueta obligatoria: "con sesgo de supervivencia"
        "n_eff_by_fold": None,  # lo escribe CV-8 con la función de CV-6 (folds)
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "derived": "regenerable desde interim; no es fuente de verdad",
    }
    (tmp / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, default=str), encoding="utf8")
    if final.exists():
        shutil.rmtree(final)
    tmp.rename(final)
    return final


def read_dataset(path: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Lee y verifica un dataset: sha256 del Parquet, hash de contenido y contratos."""
    manifest = json.loads((path / MANIFEST_FILE).read_text(encoding="utf8"))
    if sha256_file(path / DATASET_FILE) != manifest["outputs"][DATASET_FILE]["sha256"]:
        raise DatasetError(f"{path}: el Parquet no coincide con su manifiesto")
    df = pl.read_parquet(path / DATASET_FILE)
    ds.validate_dataset(df)
    if content_hash(df) != manifest["dataset_hash"]:
        raise DatasetError(f"{path}: el hash de contenido no coincide con el manifiesto")
    return df, manifest


def mask_report(df: pl.DataFrame, meta: dict[str, Any]) -> tuple[pl.DataFrame, pl.DataFrame, str]:
    """Filas por año y por máscara, y por ``price_quality``; devuelve también el Markdown."""
    by_year = (
        df.with_columns(year=pl.col("date").dt.year())
        .group_by("year")
        .agg(
            pl.col("date").n_unique().alias("dates"),
            pl.len().alias("rows"),
            pl.col("label_available").sum().alias("label_available"),
            pl.col("y_cs").is_not_null().sum().alias("with_y_cs"),
            pl.col("has_all_features").sum().alias("has_all_features"),
            pl.col("date_ok").sum().alias("date_ok"),
            pl.col("usable").sum().alias("usable"),
            pl.col("usable_adj_only").sum().alias("usable_adj_only"),
            pl.col("target_close_only").fill_null(False).sum().alias("target_close_only"),
        )
        .sort("year")
    )
    by_quality = (
        df.group_by("price_quality")
        .agg(
            pl.len().alias("rows"),
            pl.col("has_all_features").sum().alias("has_all_features"),
            pl.col("usable").sum().alias("usable"),
        )
        .sort("price_quality")
    )
    reasons = df.group_by("exit_reason").agg(pl.len().alias("rows")).sort("rows", descending=True)
    head = "\n".join(f"- `{k}`: {v}" for k, v in meta.items())
    md = (
        "# Dataset (CV-5)\n\n**Con sesgo de supervivencia** (`docs/limitaciones.md`). "
        "Filas = miembros del índice en cada fecha de decisión.\n\n"
        f"{head}\n\n## Filas por año y máscara\n{_md(by_year)}\n\n"
        f"## Por `price_quality` en t\n{_md(by_quality)}\n\n"
        f"## Motivo del target nulo (`exit_reason`)\n{_md(reasons)}\n"
    )
    return by_year, by_quality, md


def _md(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.iter_rows():
        out.append("| " + " | ".join("" if v is None else str(v) for v in row) + " |")
    return "\n".join(out)
