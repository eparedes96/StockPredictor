"""Features técnicas (CV-3, ADR 0041): ocho señales de precio hasta el cierre de ``t``.

Todas usan ``adj_close`` (regla 4) y ventanas finitas en **sesiones** del calendario de la
cotización (unión de empresas; ``transform.panel.sessions_table``). Se calculan sobre la rejilla
completa empresa x sesión: un hueco de precio de una empresa queda como nulo y anula toda señal que
lo toque (no se rellena). Las definiciones y ventanas viven en ``configs/features.yaml``
(``technical``); este módulo las lee, no las duplica.

* ``ret_Nd = ln(P_t / P_{t-N})``; ``momentum_12_1 = ln(P_{t-21} / P_{t-252})``.
* ``vol_N``: desviación típica muestral de los retornos log diarios de las N últimas sesiones, con
  al menos ``ceil(window_min_coverage * N)`` retornos válidos.
* ``dist_ma_N = P_t / media(P, N últimas sesiones) - 1``, con la misma cobertura mínima.

No hay uniones por fecha: ``features/`` no lleva lógica as-of (esa vive en ``transform/``).
Solo polars; sin pandas.
"""

from __future__ import annotations

import datetime as dt
import math
from pathlib import Path
from typing import Any

import polars as pl
import yaml

CONFIG_DIR = Path(__file__).resolve().parents[3] / "configs"

TECHNICAL_FEATURES = (
    "ret_21d",
    "ret_63d",
    "ret_126d",
    "momentum_12_1",
    "vol_20",
    "vol_60",
    "dist_ma_50",
    "dist_ma_200",
)
KINDS = {"return", "momentum", "vol", "dist_ma"}


def load_registry(config_dir: Path = CONFIG_DIR) -> dict[str, dict[str, Any]]:
    """Registro de las técnicas (``configs/features.yaml``, clave ``technical.features``)."""
    cfg = yaml.safe_load((config_dir / "features.yaml").read_text(encoding="utf8"))
    reg = cfg["technical"]["features"]
    bad = [n for n, s in reg.items() if s["kind"] not in KINDS]
    if bad:
        raise ValueError(f"tipo de feature desconocido: {bad}")
    return dict(reg)


def window_min_coverage(config_dir: Path = CONFIG_DIR) -> float:
    pre = yaml.safe_load((config_dir / "preregistered.yaml").read_text(encoding="utf8"))
    return float(pre["window_min_coverage"])


def min_obs(window: int, coverage: float) -> int:
    """Observaciones mínimas de una ventana de ``window`` sesiones (``ceil``)."""
    return math.ceil(round(coverage * window, 9))


def _expr(name: str, spec: dict[str, Any], coverage: float) -> pl.Expr:
    over = "company_id"
    lp = pl.col("lp")
    kind, w = spec["kind"], int(spec["window"])
    if kind == "return":
        return lp - lp.shift(w).over(over)
    if kind == "momentum":
        skip = int(spec["skip"])
        return lp.shift(skip).over(over) - lp.shift(w).over(over)
    if kind == "vol":
        return pl.col("r1").rolling_std(w, min_samples=min_obs(w, coverage)).over(over)
    ma = pl.col("adj_close").rolling_mean(w, min_samples=min_obs(w, coverage)).over(over)
    return pl.when(pl.col("adj_close").is_not_null()).then(pl.col("adj_close") / ma - 1.0)


def adj_close_table(prices: pl.DataFrame, prices_from: dt.date | None = None) -> pl.DataFrame:
    """``company_id, date, adj_close`` solo con ``adj_close > 0`` (el resto queda sin precio).

    Entrada de :func:`feature_table` a partir de ``prices_daily``: regla 4 (solo ``adj_close`` para
    las técnicas; ``split_only`` y ``close_only`` no la tienen) y un precio no positivo se descarta.
    """
    px = prices if prices_from is None else prices.filter(pl.col("date") >= prices_from)
    return px.select(
        "company_id",
        "date",
        pl.when(pl.col("adj_close") > 0)
        .then(pl.col("adj_close"))
        .otherwise(None)
        .alias("adj_close"),
    )


def feature_table(
    prices: pl.DataFrame,
    sessions: pl.DataFrame,
    names: tuple[str, ...] = TECHNICAL_FEATURES,
    registry: dict[str, dict[str, Any]] | None = None,
    coverage: float | None = None,
) -> pl.DataFrame:
    """``company_id, si, date, lp`` + features por (empresa, sesión) sobre la rejilla completa.

    ``prices``: ``company_id, date, adj_close`` (válidos y sin duplicados; ver ``clean_prices``).
    ``sessions``: ``si, date``. ``lp = ln(adj_close)`` queda nulo sin precio en la sesión.
    """
    registry = registry or load_registry()
    coverage = window_min_coverage() if coverage is None else coverage
    companies = prices.select("company_id").unique().sort("company_id")
    g = (
        companies.join(sessions, how="cross")
        .join(
            prices.select("company_id", "date", "adj_close"), on=["company_id", "date"], how="left"
        )
        .sort("company_id", "si")
        .with_columns(lp=pl.col("adj_close").log())
        .with_columns(r1=pl.col("lp") - pl.col("lp").shift(1).over("company_id"))
    )
    g = g.with_columns([_expr(n, registry[n], coverage).alias(n) for n in names])
    return g.select("company_id", "si", "date", "lp", *names)
