# ruff: noqa: E501
"""Backtest con costes y liquidez (CV-10, ADR 0047; costes y liquidez pre-registrados en ADR 0038).

Convierte una señal por (empresa, fecha de decisión) en carteras con rebalanceo **mensual** y mide
Sharpe, drawdown y rotación **netos de costes**. Reglas:

* **Calendario.** De las fechas de decisión del panel se toma la primera de cada mes natural. La
  entrada es el cierre de ``t+1`` (``entry_date``, regla 5 de CLAUDE.md) y la cartera se mantiene
  hasta la ``entry_date`` del siguiente rebalanceo. El último rebalanceo no tiene periodo de
  tenencia y se descarta.
* **Retorno de tenencia.** Cociente de precios entre las dos entradas, con el mismo tipo de precio
  en los dos extremos (``adj_close`` y, si falta, cierre ajustado por splits o ``close_raw``, como
  el target). Si la empresa deja de cotizar dentro del periodo se usa su último precio (sin
  inventar un retorno ni descartar el nombre): evita premiar a la cartera por perder los fracasos.
* **Carteras.** Terciles (por defecto ``long_top`` equiponderada y ``long_short`` tercil alto menos
  bajo), cartera ponderada por rango neutral al dólar (``rank_ls``), referencia equiponderada del
  universo elegible (``equal_weight``) y quintiles solo como diagnóstico (``q5`` y ``q5_q1``).
  Empates se rompen por ``company_id`` (determinista). Con menos de ``min_names`` elegibles no se
  opera en esa fecha.
* **Liquidez.** Valor negociado medio de las últimas 20 sesiones (``close_split_adjusted * volume``, causal,
  moneda local) frente a un umbral en EUR. Las filas sin volumen (``close_only``, Bolsamanía) son
  "no filtrables": la política pre-registrada las deja pasar y las marca; la variante ``strict``
  las excluye y ``no_filter`` desactiva el filtro (diagnósticos).
* **Costes (supuesto).** ``bps`` por lado sobre el nominal negociado (compras y ventas, ambas
  patas) más el ITF sobre las **compras de la pata larga** (la recompra de cortos no lleva ITF: se
  declara). Régimen ``epoch``: ITF solo desde ``from``; régimen ``today``: ITF en todo el
  histórico. Los pb de cada lado son iguales en toda la historia (no hay dato de bróker por época).
* **No modelado (declarado).** Coste de préstamo de acciones y de financiación de la pata corta,
  intereses del efectivo, retenciones de dividendos (retorno bruto), liquidación final, impacto
  por tamaño, restricciones a la venta en corto. ``long_short`` es un diagnóstico del contenido de
  la señal, no una estrategia ejecutable por un minorista.
* **Sesgo.** La señal solo existe donde hay etiqueta madura (filas de test del walk-forward), así
  que los nombres que desaparecen en menos de N días no entran en la cartera: sesgo adicional a
  favor del backtest. Todo resultado va "con sesgo de supervivencia" y "supuesto".

Solo polars y numpy.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import polars as pl

SURVIVORSHIP_TAG = "con sesgo de supervivencia"
ASSUMPTION_TAG = "supuesto"
PERIODS_PER_YEAR = 12
LIQ_WINDOW = 20
LIQ_MIN_OBS = 16  # sesiones con volumen dentro de la ventana de 20
SCHEMES = ("long_top", "long_short", "rank_ls", "equal_weight", "q5", "q5_q1")
DIAGNOSTIC_SCHEMES = ("q5", "q5_q1")
LONG_ONLY = ("long_top", "equal_weight", "q5")
VARIANTS = ("primary", "strict", "no_filter")
BOOT_BLOCK = 3
DEFAULT_BOOT = 2000
DEFAULT_SEED = 20261129
KINDS = (("p_adj", "adj_close"), ("p_split", "close_split_adjusted"), ("p_raw", "close_raw"))


@dataclass(frozen=True)
class CostSpec:
    """Escenarios de coste pre-registrados (``vertical_cut.costs``)."""

    bps_per_side: dict[str, float]
    regimes: tuple[str, ...]
    itf_rate: float
    itf_from: dt.date
    label: str = ASSUMPTION_TAG

    @classmethod
    def from_preregistered(cls, pre: dict[str, Any]) -> CostSpec:
        c = pre["vertical_cut"]["costs"]
        itf = c["spain_itf_on_buys"]
        d = itf["from"]
        return cls(
            bps_per_side={k: float(v) for k, v in c["scenarios_bps_per_side"].items()},
            regimes=tuple(c["regimes"]),
            itf_rate=float(itf["rate"]),
            itf_from=d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)),
        )

    def itf(self, entry: dt.date, regime: str) -> float:
        if regime == "today":
            return self.itf_rate
        if regime == "epoch":
            return self.itf_rate if entry >= self.itf_from else 0.0
        raise ValueError(f"régimen de coste desconocido: {regime}")


@dataclass(frozen=True)
class BacktestSpec:
    min_names: int = 10
    min_value_eur: float = 1_000_000.0
    n_groups: int = 3
    n_boot: int = DEFAULT_BOOT
    seed: int = DEFAULT_SEED
    schemes: tuple[str, ...] = SCHEMES


@dataclass
class PeriodRecord:
    """Un rebalanceo de una cartera: retorno bruto y flujos antes de costes."""

    date: dt.date
    entry_date: dt.date
    gross: float
    traded: float  # nominal negociado (compras + ventas, ambas patas), sobre capital 1 por pata
    buys_long: float  # compras de la pata larga (base del ITF)
    n_long: int
    n_short: int


@dataclass
class Portfolio:
    scheme: str
    periods: list[PeriodRecord] = field(default_factory=list)


# ---------------------------------------------------------------- liquidez y calendario


def liquidity_table(prices: pl.DataFrame) -> pl.DataFrame:
    """``company_id, date, traded_value_20, has_volume``: media de ``close_split_adjusted*volume`` de las
    últimas ``LIQ_WINDOW`` sesiones de la empresa hasta ``date`` inclusive (causal).

    Con menos de ``LIQ_MIN_OBS`` sesiones con volumen en la ventana, el valor es nulo y
    ``has_volume`` falso (filas ``close_only`` sin volumen: "no filtrables").
    """
    if not {"volume", "close_split_adjusted"} <= set(prices.columns):
        # interim sin volumen (p. ej. datos sintéticos): nada es filtrable
        return prices.select(
            "company_id", "date",
            traded_value_20=pl.lit(None, dtype=pl.Float64), has_volume=pl.lit(False),
        )  # fmt: skip
    tv = (
        prices.sort("company_id", "date")
        .with_columns(
            tv=(pl.col("close_split_adjusted").cast(pl.Float64) * pl.col("volume").cast(pl.Float64))
        )
        .with_columns(
            traded_value_20=pl.col("tv")
            .rolling_mean(LIQ_WINDOW, min_samples=LIQ_MIN_OBS)
            .over("company_id")
        )
    )
    return tv.select(
        "company_id", "date", "traded_value_20", has_volume=pl.col("traded_value_20").is_not_null()
    )


def monthly_schedule(panel: pl.DataFrame) -> pl.DataFrame:
    """Fechas de rebalanceo: la primera fecha de decisión de cada mes natural.

    Devuelve ``date, entry_date, next_entry_date`` (la última no tiene siguiente y se descarta).
    """
    dec = (
        panel.group_by("date")
        .agg(pl.col("entry_date").first())
        .sort("date")
        .with_columns(ym=pl.col("date").dt.year() * 100 + pl.col("date").dt.month())
        .group_by("ym", maintain_order=True)
        .first()
        .sort("date")
    )
    return dec.select("date", "entry_date", next_entry_date=pl.col("entry_date").shift(-1)).filter(
        pl.col("next_entry_date").is_not_null()
    )


def holding_returns(prices: pl.DataFrame, pairs: pl.DataFrame) -> pl.DataFrame:
    """Retorno de tenencia por (empresa, rebalanceo).

    ``prices``: salida de ``transform.target.price_table`` (``p_adj, p_split, p_raw``).
    ``pairs``: ``company_id, date, entry_date, next_entry_date``. Devuelve además de ``ret`` el
    ``kind`` de precio y ``exited`` (el último precio es anterior a ``next_entry_date``).
    Si no hay precio de salida alguno, ``ret`` es nulo (la empresa no se puede valorar).
    """
    out = pairs.sort("next_entry_date")
    rets: list[str] = []
    for col, _kind in KINDS:
        px = prices.filter(pl.col(col).is_not_null()).select("company_id", "date", col).sort("date")
        entry = px.rename({"date": "d_e", col: f"e_{col}"})
        out = out.sort("entry_date").join(
            entry, left_on=["company_id", "entry_date"], right_on=["company_id", "d_e"], how="left"
        )
        exit_ = px.rename({"date": f"x_date_{col}", col: f"x_{col}"})
        out = out.sort("next_entry_date").join_asof(
            exit_,
            left_on="next_entry_date",
            right_on=f"x_date_{col}",
            by="company_id",
            strategy="backward",
            check_sortedness=False,
        )
        ok = (
            pl.col(f"e_{col}").is_not_null()
            & pl.col(f"x_{col}").is_not_null()
            & (pl.col(f"x_date_{col}") > pl.col("entry_date"))
        )
        out = out.with_columns(
            pl.when(ok).then(pl.col(f"x_{col}") / pl.col(f"e_{col}") - 1.0).alias(f"ret_{col}"),
            pl.when(ok).then(pl.col(f"x_date_{col}")).alias(f"xd_{col}"),
        )
        rets.append(col)
    ret = pl.coalesce([pl.col(f"ret_{c}") for c in rets])
    xd = pl.coalesce([pl.col(f"xd_{c}") for c in rets])
    kind = pl.coalesce(
        [pl.when(pl.col(f"ret_{c}").is_not_null()).then(pl.lit(k)) for c, k in KINDS]
    )
    return out.select(
        "company_id", "date", "entry_date", "next_entry_date",
        ret.alias("ret"), kind.alias("kind"),
        (xd < pl.col("next_entry_date")).alias("exited"),
    ).sort("date", "company_id")  # fmt: skip


# ---------------------------------------------------------------- carteras


def scheme_weights(
    ids: Sequence[str], signal: Sequence[float], scheme: str, n_groups: int = 3
) -> tuple[dict[str, float], dict[str, float]]:
    """Pesos ``(largos, cortos)`` positivos de una cartera; cada pata suma 1 (o 0 si no existe).

    Orden por señal ascendente con desempate por ``company_id``.
    """
    n = len(ids)
    order = sorted(range(n), key=lambda i: (signal[i], ids[i]))
    names = [ids[i] for i in order]  # de peor a mejor señal
    groups = 5 if scheme in ("q5", "q5_q1") else n_groups
    k = max(1, n // groups)
    if scheme in ("long_top", "q5"):
        top = names[-k:]
        return {c: 1.0 / k for c in top}, {}
    if scheme in ("long_short", "q5_q1"):
        top, bot = names[-k:], names[:k]
        return {c: 1.0 / k for c in top}, {c: 1.0 / k for c in bot}
    if scheme == "equal_weight":
        return {c: 1.0 / n for c in names}, {}
    if scheme == "rank_ls":
        mid = (n - 1) / 2.0
        dev = {c: i - mid for i, c in enumerate(names)}
        pos = {c: v for c, v in dev.items() if v > 0}
        neg = {c: -v for c, v in dev.items() if v < 0}
        sp, sn = sum(pos.values()), sum(neg.values())
        return (
            {c: v / sp for c, v in pos.items()} if sp > 0 else {},
            {c: v / sn for c, v in neg.items()} if sn > 0 else {},
        )
    raise ValueError(f"cartera desconocida: {scheme}")


def _drift(w: dict[str, float], r: dict[str, float]) -> dict[str, float]:
    """Pesos de una pata tras un periodo, renormalizados a suma 1 (capital de la pata fijo)."""
    if not w:
        return {}
    grown = {c: v * (1.0 + r[c]) for c, v in w.items()}
    tot = sum(grown.values())
    return {c: v / tot for c, v in grown.items()} if tot > 0 else {}


def _leg_trade(new: dict[str, float], old: dict[str, float]) -> tuple[float, float]:
    """(compras, ventas) de una pata para pasar de ``old`` (ya derivado) a ``new``."""
    buys = sells = 0.0
    for c in set(new) | set(old):
        d = new.get(c, 0.0) - old.get(c, 0.0)
        if d > 0:
            buys += d
        else:
            sells -= d
    return buys, sells


def eligible_names(day: pl.DataFrame, variant: str, min_value: float) -> pl.DataFrame:
    """Aplica el filtro de liquidez de la variante a las filas de una fecha.

    ``primary`` (pre-registrado): excluye solo con volumen conocido y bajo el umbral; sin volumen
    pasa y queda marcado. ``strict``: además excluye las sin volumen. ``no_filter``: nada.
    """
    if variant == "no_filter":
        return day
    low = pl.col("has_volume") & (pl.col("traded_value_20") < min_value)
    if variant == "primary":
        return day.filter(~low)
    if variant == "strict":
        return day.filter(pl.col("has_volume") & ~low)
    raise ValueError(f"variante de liquidez desconocida: {variant}")


def build_portfolios(
    panel: pl.DataFrame,
    signal: str,
    returns: pl.DataFrame,
    liquidity: pl.DataFrame,
    schedule: pl.DataFrame,
    spec: BacktestSpec,
    variant: str = "primary",
) -> dict[str, Portfolio]:
    """Simula todas las carteras (sin costes) de una señal y una variante de liquidez."""
    base = (
        panel.filter(pl.col(signal).is_not_null())
        .join(schedule.select("date", "next_entry_date"), on="date", how="inner")
        .join(liquidity, on=["company_id", "date"], how="left")
        .with_columns(pl.col("has_volume").fill_null(False))
        .join(
            returns.select("company_id", "date", "ret"),
            on=["company_id", "date"],
            how="left",
        )
        .filter(pl.col("ret").is_not_null())
    )
    ports = {s: Portfolio(s) for s in spec.schemes}
    prev: dict[str, tuple[dict[str, float], dict[str, float], dict[str, float]]] = {}
    for d in schedule["date"].to_list():
        day = eligible_names(base.filter(pl.col("date") == d), variant, spec.min_value_eur)
        if day.height < spec.min_names:
            continue
        ids = day["company_id"].to_list()
        sig = day[signal].to_list()
        r = dict(zip(ids, day["ret"].to_list(), strict=True))
        entry = day["entry_date"][0]
        for s in spec.schemes:
            wl, ws = scheme_weights(ids, sig, s, spec.n_groups)
            ol, os_, last_r = prev.get(s, ({}, {}, {}))
            bl, sl = _leg_trade(wl, _drift(ol, last_r))
            bs, ss = _leg_trade(ws, _drift(os_, last_r))
            gross = sum(w * r[c] for c, w in wl.items()) - sum(w * r[c] for c, w in ws.items())
            ports[s].periods.append(
                PeriodRecord(d, entry, gross, bl + sl + bs + ss, bl, len(wl), len(ws))
            )
            prev[s] = (wl, ws, r)
    return ports


# ---------------------------------------------------------------- métricas


def net_returns(port: Portfolio, costs: CostSpec, scenario: str, regime: str) -> np.ndarray:
    bps = costs.bps_per_side[scenario] * 1e-4
    out = []
    for p in port.periods:
        out.append(p.gross - bps * p.traded - costs.itf(p.entry_date, regime) * p.buys_long)
    return np.asarray(out, dtype=float)


def max_drawdown(r: np.ndarray) -> float:
    """Mayor caída pico-valle de la curva compuesta (negativa o cero)."""
    if r.size == 0:
        return float("nan")
    eq = np.concatenate([[1.0], np.cumprod(1.0 + r)])
    peak = np.maximum.accumulate(eq)
    return float(np.min(eq / peak - 1.0))


def sharpe(r: np.ndarray, periods: int = PERIODS_PER_YEAR) -> float:
    """Sharpe anualizado con tasa libre cero (declarado)."""
    if r.size < 3:
        return float("nan")
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r) / sd * math.sqrt(periods)) if sd > 0 else float("nan")


def sharpe_ci(
    r: np.ndarray, n_boot: int, seed: int, block: int = BOOT_BLOCK, level: float = 0.95
) -> tuple[float, float]:
    """Intervalo percentil del Sharpe por bootstrap circular de bloques de ``block`` periodos."""
    n = r.size
    if n < 2 * block or n_boot <= 0:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block)
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    idx = ((starts[:, :, None] + np.arange(block)[None, None, :]) % n).reshape(n_boot, -1)[:, :n]
    sample = r[idx]
    sd = sample.std(axis=1, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sh = np.where(sd > 0, sample.mean(axis=1) / sd * math.sqrt(PERIODS_PER_YEAR), np.nan)
    lo, hi = np.nanpercentile(sh, [(1 - level) / 2 * 100, (1 + level) / 2 * 100])
    return float(lo), float(hi)


def performance(
    net: np.ndarray, port: Portfolio, gross_only: bool = False, ci: tuple[int, int] | None = None
) -> dict[str, Any]:
    """Métricas de una serie mensual de retornos netos (o brutos)."""
    n = net.size
    out: dict[str, Any] = {"n_periods": n}
    if n == 0:
        return out
    traded = np.asarray([p.traded for p in port.periods], dtype=float)
    out.update(
        ann_return=float(np.mean(net) * PERIODS_PER_YEAR),
        ann_vol=float(np.std(net, ddof=1) * math.sqrt(PERIODS_PER_YEAR)) if n > 1 else float("nan"),
        sharpe=sharpe(net),
        max_drawdown=max_drawdown(net),
        cum_return=float(np.prod(1.0 + net) - 1.0),
        hit_rate=float(np.mean(net > 0)),
        turnover_oneway_per_rebalance=float(np.mean(traded) / 2.0),
        turnover_oneway_per_year=float(np.mean(traded) / 2.0 * PERIODS_PER_YEAR),
    )
    if ci and not gross_only:
        lo, hi = sharpe_ci(net, ci[0], ci[1])
        out.update(sharpe_ci_lo=lo, sharpe_ci_hi=hi)
        out["ci_includes_zero"] = bool(lo <= 0 <= hi) if math.isfinite(lo) else None
    return out


def evaluate_portfolios(
    ports: dict[str, Portfolio],
    costs: CostSpec,
    spec: BacktestSpec,
    with_ci: bool = True,
) -> dict[str, Any]:
    """Para cada cartera: bruto y los 3 escenarios × 2 regímenes, más exceso sobre la
    equiponderada para las carteras solo largas."""
    res: dict[str, Any] = {}
    ci = (spec.n_boot, spec.seed) if with_ci else None
    ew_net = (
        {
            (sc, rg): net_returns(ports["equal_weight"], costs, sc, rg)
            for sc in costs.bps_per_side
            for rg in costs.regimes
        }
        if "equal_weight" in ports
        else {}
    )
    for s, port in ports.items():
        gross = np.asarray([p.gross for p in port.periods], dtype=float)
        entry: dict[str, Any] = {
            "gross": performance(gross, port, gross_only=True),
            "diagnostic": s in DIAGNOSTIC_SCHEMES,
            "long_only": s in LONG_ONLY,
            "mean_n_long": float(np.mean([p.n_long for p in port.periods])) if port.periods else 0.0,
            "mean_n_short": float(np.mean([p.n_short for p in port.periods])) if port.periods else 0.0,
            "costs": {},
        }  # fmt: skip
        for rg in costs.regimes:
            for sc in costs.bps_per_side:
                net = net_returns(port, costs, sc, rg)
                m = performance(net, port, ci=ci)
                if s in LONG_ONLY and s != "equal_weight" and (sc, rg) in ew_net:
                    ew = ew_net[(sc, rg)]
                    if net.size and ew.size == net.size:
                        m["excess_vs_equal_weight_ann"] = float(
                            np.mean(net - ew) * PERIODS_PER_YEAR
                        )
                entry["costs"][f"{rg}/{sc}"] = m
        res[s] = entry
    return res


def liquidity_diagnostics(
    panel: pl.DataFrame, liquidity: pl.DataFrame, schedule: pl.DataFrame, min_value: float
) -> dict[str, Any]:
    """Cuántas filas (fecha de rebalanceo × empresa) quedan fuera de cada variante."""
    d = (
        panel.join(schedule.select("date"), on="date", how="inner")
        .join(liquidity, on=["company_id", "date"], how="left")
        .with_columns(pl.col("has_volume").fill_null(False))
    )
    n = d.height
    if n == 0:
        return {"rows": 0}
    low = d.filter(pl.col("has_volume") & (pl.col("traded_value_20") < min_value)).height
    nov = d.filter(~pl.col("has_volume")).height
    return {
        "rows": n,
        "excluded_below_threshold": low,
        "excluded_below_threshold_share": low / n,
        "no_volume_flagged": nov,
        "no_volume_share": nov / n,
        "min_value_eur": min_value,
        "median_traded_value_20": float(d["traded_value_20"].drop_nulls().median() or float("nan")),  # type: ignore[arg-type]
    }


def run_backtest(
    panel: pl.DataFrame,
    prices: pl.DataFrame,
    signals: Sequence[str],
    costs: CostSpec,
    spec: BacktestSpec,
    raw_prices: pl.DataFrame,
    primary_signal: str,
) -> dict[str, Any]:
    """Backtest completo.

    ``panel``: ``company_id, date, entry_date`` y las columnas de señal. ``prices``: ``price_table``.
    ``raw_prices``: ``prices_daily`` del interim (volumen y cierre sin ajustar por dividendos).
    Variantes de liquidez ``strict`` y ``no_filter`` solo para la señal principal y sin intervalos.
    """
    schedule = monthly_schedule(panel)
    pairs = (
        panel.join(schedule, on=["date", "entry_date"], how="inner")
        .select("company_id", "date", "entry_date", "next_entry_date")
        .unique()
    )
    rets = holding_returns(prices, pairs)
    liq = liquidity_table(raw_prices)
    out: dict[str, Any] = {
        "n_rebalances": schedule.height,
        "first_rebalance": schedule["date"].min(),
        "last_rebalance": schedule["date"].max(),
        "unvalued_name_periods": rets.filter(pl.col("ret").is_null()).height,
        "exited_name_periods": rets.filter(pl.col("exited").fill_null(False)).height,
        "name_periods": rets.height,
        "liquidity": liquidity_diagnostics(panel, liq, schedule, spec.min_value_eur),
        "signals": {},
        "liquidity_variants": {},
    }
    for sg in signals:
        ports = build_portfolios(panel, sg, rets, liq, schedule, spec, "primary")
        out["signals"][sg] = evaluate_portfolios(ports, costs, spec, with_ci=True)
    for v in VARIANTS[1:]:
        ports = build_portfolios(panel, primary_signal, rets, liq, schedule, spec, v)
        out["liquidity_variants"][v] = evaluate_portfolios(ports, costs, spec, with_ci=False)
    return out
