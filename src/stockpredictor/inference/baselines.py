"""Predicciones de los baselines para una fecha de decisión (CV-4, ADR 0044).

Un solo código para el archivo hacia delante y para reconstruir una fecha histórica: las features
salen de ``features.technical`` y ``features.baselines`` (CV-3), la normalización de
``transform.normalize``, el calendario y el universo de ``transform.panel``, y el componente de
mercado de ``transform.market`` sobre el target de ``transform.target``. Aquí solo se ensambla.

* ``t`` = última sesión del calendario ``<= as_of``; solo se usa información hasta su cierre.
* Frescura: si ``t`` queda a más de ``max_stale_weekdays`` días laborables de ``as_of``, o si menos
  de ``min_members_with_prices`` de los miembros tienen precio en ``t`` (descarga a medias), se
  bloquea y no se predice.
* Baselines transversales (``prediction_kind = cs_score``): la señal cruda (``prediction``) y su
  rango transversal en [-0,5, 0,5] (``prediction_rank``) entre los miembros con señal válida; con
  menos de ``min_eligible_names_per_date`` el rango queda nulo. No es un retorno esperado.
* Componente de mercado (``market_return``, ``company_id = __market__``): media expansiva de
  ``y_med`` con ``label_end_date <= t`` (ADR 0029), por horizonte.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import yaml

from stockpredictor.features import baselines as bl
from stockpredictor.features import technical
from stockpredictor.quality import predictions as pq
from stockpredictor.registry import models as reg
from stockpredictor.transform import market, target
from stockpredictor.transform.normalize import rank_normalize
from stockpredictor.transform.panel import (
    build_skeleton,
    horizon_calendar,
    membership_flag,
    sessions_table,
)

log = logging.getLogger(__name__)
CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs"
MANIFEST_FILE = "manifest.json"
PRICES_FILE = "prices_daily.parquet"
EVENTS_FILE = "price_adjustment_events.parquet"

SIGNAL_TO_MODEL = {v["signal"]: k for k, v in reg.SIGNAL_MODELS.items()}


class BlockedError(RuntimeError):
    """No se predice: datos obsoletos o incompletos. Salida de la CLI distinta de cero."""


class TestDataError(RuntimeError):
    """El interim contiene datos de prueba: no entran en el archivo real (regla 9)."""

    __test__ = False  # pytest: no es una clase de test


@dataclass(frozen=True)
class Settings:
    horizons: tuple[int, ...]
    sampling: dict[int, str]
    max_stale_weekdays: int
    min_members_with_prices: float
    min_names: int
    universe_id: str = "ibex35"

    @classmethod
    def load(cls, config_dir: Path = CONFIG_DIR) -> Settings:
        def y(name: str) -> dict[str, Any]:
            return yaml.safe_load((config_dir / name).read_text(encoding="utf8"))  # type: ignore[no-any-return]

        hz, pre, inf = y("horizons.yaml"), y("preregistered.yaml"), y("inference.yaml")
        return cls(
            horizons=tuple(int(h) for h in hz["horizons_days"]),
            sampling={int(h): f for h, f in hz["decision_date_sampling"].items()},
            max_stale_weekdays=int(inf["freshness"]["max_stale_weekdays"]),
            min_members_with_prices=float(pre["index_coverage"]["min_members_with_prices"]),
            min_names=int(pre["min_eligible_names_per_date"]),
        )


@dataclass
class Interim:
    prices: pl.DataFrame
    events: pl.DataFrame | None
    interim_hash: str
    prices_sha256: str


def load_interim(interim_dir: Path) -> Interim:
    manifest = json.loads((interim_dir / MANIFEST_FILE).read_text(encoding="utf8"))
    events_path = interim_dir / EVENTS_FILE
    return Interim(
        prices=pl.read_parquet(interim_dir / PRICES_FILE),
        events=pl.read_parquet(events_path) if events_path.exists() else None,
        interim_hash=str(manifest["interim_hash"]),
        prices_sha256=str(manifest["outputs"][PRICES_FILE]["sha256"]),
    )


def latest_interim_dir(root: Path) -> Path:
    """El interim más reciente por ``built_at`` del manifiesto."""
    dirs = [d for d in root.glob("*") if (d / MANIFEST_FILE).exists()] if root.exists() else []
    if not dirs:
        raise FileNotFoundError(f"no hay ningún interim de precios en {root}")

    def built(d: Path) -> str:
        return str(json.loads((d / MANIFEST_FILE).read_text(encoding="utf8"))["built_at"])

    return max(dirs, key=built)


@dataclass
class Prediction:
    rows: pl.DataFrame
    decision_date: dt.date
    data_as_of: dt.date
    n_members: int
    n_members_with_price: int
    warnings: list[str] = field(default_factory=list)


def decision_session(sessions: pl.DataFrame, as_of: dt.date) -> tuple[int, dt.date]:
    """``(si, fecha)`` de la última sesión ``<= as_of``."""
    prior = sessions.filter(pl.col("date") <= as_of)
    if prior.height == 0:
        raise BlockedError(f"no hay ninguna sesión en los datos hasta {as_of}")
    last = prior.row(prior.height - 1, named=True)
    return int(last["si"]), last["date"]


def check_freshness(t: dt.date, as_of: dt.date, max_stale_weekdays: int) -> int:
    """Días laborables entre la última sesión y ``as_of``; bloquea si superan el máximo."""
    stale = int(np.busday_count(t, as_of))
    if stale > max_stale_weekdays:
        raise BlockedError(
            f"datos obsoletos: la última sesión es {t} y as-of es {as_of} "
            f"({stale} días laborables de retraso; máximo {max_stale_weekdays})"
        )
    return stale


def _next_weekday(d: dt.date) -> dt.date:
    return dt.date.fromisoformat(str(np.busday_offset(d, 1, roll="forward")))


def build_predictions(
    inter: Interim,
    intervals: pl.DataFrame,
    as_of: dt.date,
    settings: Settings,
    *,
    prices_from: dt.date | None = None,
    horizons: tuple[int, ...] | None = None,
    commit: str | None = None,
    archived_at: dt.datetime | None = None,
    allow_test_data: bool = False,
) -> Prediction:
    """Filas de ``predictions_archive`` para la sesión ``t <= as_of`` (sin escribir nada)."""
    prices = inter.prices
    is_test = bool("is_test_data" in prices.columns and prices["is_test_data"].any())
    if is_test and not allow_test_data:
        raise TestDataError("el interim contiene filas is_test_data: no se archiva como real")
    px = prices if prices_from is None else prices.filter(pl.col("date") >= prices_from)
    ptab = target.price_table(px)
    sessions = sessions_table(ptab)
    data_as_of: dt.date = sessions["date"].max()  # type: ignore[assignment]
    t_si, t = decision_session(sessions, as_of)
    check_freshness(t, as_of, settings.max_stale_weekdays)

    t_sessions = sessions.filter(pl.col("si") == t_si)
    members = membership_flag(t_sessions, intervals).filter(pl.col("in_universe"))
    if members.height == 0:
        raise BlockedError(f"el universo está vacío en {t}")
    priced = ptab.filter(pl.col("date") == t).select("company_id").unique()
    with_price = members.join(priced, on="company_id", how="inner").height
    cov = with_price / members.height
    if cov < settings.min_members_with_prices:
        raise BlockedError(
            f"descarga incompleta: solo {with_price} de {members.height} miembros "
            f"({cov:.0%}) tienen precio en {t} (mínimo {settings.min_members_with_prices:.0%})"
        )
    warnings: list[str] = []

    feats = technical.feature_table(technical.adj_close_table(px), sessions)
    at_t = feats.filter(pl.col("si") == t_si).join(
        members.select("company_id"), on="company_id", how="inner"
    )
    sig = bl.baseline_signals(at_t)

    horizons = horizons or settings.horizons
    when = archived_at or dt.datetime.now(dt.UTC)
    base = {
        "decision_date": t,
        "data_as_of": data_as_of,
        "snapshot_id": inter.interim_hash,
        "data_hash": inter.prices_sha256,
        "made_ex_post": data_as_of > t,
        "archived_at": when,
        "code_commit": commit,
        "is_test_data": is_test,
        "schema_version": pq.PREDICTIONS_SCHEMA_VERSION,
    }
    defs = {(d.model_id, d.horizon_days): d for d in reg.baseline_definitions(list(horizons))}
    parts: list[pl.DataFrame] = []
    next_entry = _next_weekday(t)
    for h in horizons:
        cal = horizon_calendar(sessions, h, keep_immature=True).filter(pl.col("si") == t_si)
        mature = bool(cal["label_available"][0])
        end = cal["label_end_date"][0] if mature else next_entry + dt.timedelta(days=h)
        common = {
            **base,
            "horizon_days": h,
            "prediction_status": "matured" if mature else "pending",
            "label_end_date_expected": end,
            "label_end_date_exact": mature,
        }
        for signal, model_id in SIGNAL_TO_MODEL.items():
            d = defs[(model_id, h)]
            valid = sig.filter(pl.col(signal).is_not_null()).select("company_id", "date", signal)
            if valid.height == 0:
                warnings.append(f"{model_id} h{h}: sin señal válida en {t}")
                continue
            ranked = rank_normalize(valid, [signal], min_names=settings.min_names)
            if valid.height < settings.min_names:
                warnings.append(
                    f"{model_id} h{h}: solo {valid.height} nombres con señal "
                    f"(< {settings.min_names}); sin rango"
                )
            parts.append(
                valid.select(
                    "company_id",
                    pl.col(signal).alias("prediction"),
                    ranked[signal].alias("prediction_rank"),
                ).with_columns(
                    model_id=pl.lit(model_id),
                    model_version=pl.lit(d.model_version),
                    prediction_kind=pl.lit("cs_score"),
                    **{k: pl.lit(v) for k, v in common.items()},
                )
            )
        mc = _market_component(sessions, intervals, ptab, inter.events, h, t, settings)
        d = defs[(reg.MARKET_MODEL_ID, h)]
        if mc is None:
            warnings.append(f"{reg.MARKET_MODEL_ID} h{h}: sin etiquetas maduras antes de {t}")
        else:
            parts.append(
                pl.DataFrame(
                    {"company_id": [pq.MARKET_COMPANY_ID], "prediction": [mc]}
                ).with_columns(
                    prediction_rank=pl.lit(None, dtype=pl.Float64),
                    model_id=pl.lit(d.model_id),
                    model_version=pl.lit(d.model_version),
                    prediction_kind=pl.lit("market_return"),
                    **{k: pl.lit(v) for k, v in common.items()},
                )
            )
    rows = _cast(pl.concat(parts)) if parts else pq.empty_predictions()
    rows = rows.sort("horizon_days", "model_id", "company_id")
    pq.validate_predictions_archive(rows)
    return Prediction(rows, t, data_as_of, members.height, with_price, warnings)


def _market_component(
    sessions: pl.DataFrame,
    intervals: pl.DataFrame,
    ptab: pl.DataFrame,
    events: pl.DataFrame | None,
    horizon: int,
    t: dt.date,
    settings: Settings,
) -> float | None:
    skel = build_skeleton(sessions, intervals, horizon, settings.sampling[horizon])
    tgt = target.compute_target(skel, ptab, events=events, min_names=settings.min_names)
    rows = market.mature_market_rows(tgt)
    out = market.expanding_market_component(rows, [t])
    return out["market_component"][0]  # type: ignore[no-any-return]


def _cast(df: pl.DataFrame) -> pl.DataFrame:
    return df.select([pl.col(c).cast(tp) for c, tp in pq.PREDICTIONS_COLUMNS.items()])


@dataclass
class ArchiveRun:
    prediction: Prediction
    appended: Any  # archive.AppendResult
    registered: list[Path]
    run_dir: Path | None


def predict_and_archive(
    interim_dir: Path,
    intervals: pl.DataFrame,
    as_of: dt.date,
    *,
    archive_root: Path,
    models_dir: Path,
    runs_dir: Path | None,
    settings: Settings | None = None,
    prices_from: dt.date | None = None,
    commit: str | None = None,
    universe_id: str = "ibex35",
) -> ArchiveRun:
    """Predice, registra las definiciones, archiva (añadir-solo) y deja el resumen del run."""
    from stockpredictor.inference import archive

    settings = settings or Settings.load()
    commit = commit if commit is not None else reg._git_commit()
    inter = load_interim(interim_dir)
    pred = build_predictions(
        inter, intervals, as_of, settings, prices_from=prices_from, commit=commit
    )
    defs = reg.baseline_definitions(list(settings.horizons), universe_id=universe_id)
    registered = [reg.register_baseline(models_dir, universe_id, d, commit=commit) for d in defs]
    appended = archive.append(archive_root, pred.rows)
    run_dir = None
    if runs_dir is not None:
        run_dir = _write_run(runs_dir, pred, appended, settings, interim_dir, commit)
    return ArchiveRun(pred, appended, registered, run_dir)


def _write_run(
    runs_dir: Path,
    pred: Prediction,
    appended: Any,
    settings: Settings,
    interim_dir: Path,
    commit: str | None,
) -> Path:
    snapshot = pred.rows["snapshot_id"][0] if pred.rows.height else "none"
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S")  # una carpeta por ejecución
    run_dir = runs_dir / f"{pred.decision_date}_cv4_{snapshot[:8]}_{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "phase": "CV-4",
        "decision_date": str(pred.decision_date),
        "data_as_of": str(pred.data_as_of),
        "interim_dir": str(interim_dir),
        "snapshot_id": snapshot,
        "data_hash": pred.rows["data_hash"][0] if pred.rows.height else None,
        "commit": commit,
        "seeds": None,  # sin aleatoriedad
        "config": {
            "horizons": list(settings.horizons),
            "max_stale_weekdays": settings.max_stale_weekdays,
            "min_members_with_prices": settings.min_members_with_prices,
            "min_names": settings.min_names,
        },
        "rows": pred.rows.height,
        "written": appended.written,
        "skipped_identical": appended.skipped_identical,
        "skipped_other_data": appended.skipped_other_data,
        "members": pred.n_members,
        "members_with_price": pred.n_members_with_price,
        "made_ex_post": bool(pred.rows["made_ex_post"][0]) if pred.rows.height else None,
        "warnings": pred.warnings,
        "label": "con sesgo de supervivencia",
    }
    (run_dir / "run.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf8")
    return run_dir
