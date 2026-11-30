# ruff: noqa: E501
"""MH-3: costes y rotación por horizonte (plan fase 2, sección 4; ADR 0047 y 0050).

Responde a una pregunta: **¿a qué coste por operación pierde cada horizonte su ventaja bruta?**
Para cada horizonte activo (h30, h90, h182, h365) y cada baseline transversal (momentum 12-1,
reversión 1m, baja volatilidad 60) se simula la cartera del **tercil alto, solo largos,
equiponderada**, con tenencia igual al horizonte (rebalanceo cada ``N`` días naturales, sin
solape) y la referencia equiponderada del universo elegible con el mismo calendario. Se miden:

* rotación unidireccional por rebalanceo y por año (cartera y referencia);
* ventaja bruta de la cartera sobre la equiponderada (media por periodo, anualizada, error típico);
* ventaja neta con los escenarios pre-registrados (10/25/50 pb por lado) y los regímenes de ITF;
* **break-even**: pb por lado al que la ventaja media sobre la equiponderada se anula, y al que el
  retorno medio de la cartera se anula (frente a efectivo), sin ITF, con ITF de la época y con ITF
  de hoy.

Todo reutiliza ``evaluation/backtest`` (carteras, liquidez, costes pre-registrados, ITF sobre
compras). Ventana de evaluación: la fuera de muestra del walk-forward (train 8 años, embargo y
bloque reservado de 3 años **sin tocar**, ADR 0021), la misma que P1-0 y MH-2. Las reglas no se
entrenan, así que no hay hashes de modelo ni presupuesto de trials. Resultados "con sesgo de
supervivencia" y "supuesto"; descriptivo, sin contraste ni selección.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import polars as pl

from stockpredictor.evaluation import backtest as bt

SCHEMES = ("long_top", "equal_weight")
DAYS_PER_YEAR = 365.25
T_MIN = 2.0  # |t| mínimo para que la ventaja bruta sea distinguible de cero (descriptivo)


def spaced_schedule(panel: pl.DataFrame, horizon_days: int) -> pl.DataFrame:
    """Fechas de rebalanceo separadas ``>= horizon_days`` días naturales entre entradas.

    Toma la primera fecha de decisión y después la primera cuya entrada (cierre de ``t+1``) cae
    ``horizon_days`` o más después de la entrada anterior: la tenencia cubre el horizonte y no
    hay solape. Devuelve ``date, entry_date, next_entry_date``; el último no tiene siguiente y se
    descarta (como en ``backtest.monthly_schedule``).
    """
    dec = panel.group_by("date").agg(pl.col("entry_date").first()).sort("date")
    picked: list[tuple[dt.date, dt.date]] = []
    for d, e in dec.iter_rows():
        if not picked or (e - picked[-1][1]).days >= horizon_days:
            picked.append((d, e))
    out = pl.DataFrame(picked, schema={"date": pl.Date, "entry_date": pl.Date}, orient="row")
    return out.select("date", "entry_date", next_entry_date=pl.col("entry_date").shift(-1)).filter(
        pl.col("next_entry_date").is_not_null()
    )


def _arrays(port: bt.Portfolio) -> dict[str, np.ndarray]:
    ps = port.periods
    return {
        "gross": np.asarray([p.gross for p in ps], dtype=float),
        "traded": np.asarray([p.traded for p in ps], dtype=float),
        "buys": np.asarray([p.buys_long for p in ps], dtype=float),
        "entry": np.asarray([p.entry_date.toordinal() for p in ps], dtype=float),
    }


def _itf(costs: bt.CostSpec, entries: Sequence[dt.date], regime: str) -> np.ndarray:
    return np.asarray([costs.itf(e, regime) for e in entries], dtype=float)


def breakeven_bps(
    gross: np.ndarray, traded: np.ndarray, buys: np.ndarray, itf: np.ndarray
) -> float:
    """pb por lado que anulan la media de ``gross - bps*1e-4*traded - itf*buys``.

    Devuelve ``inf`` si la media de nominal negociado es <= 0 y la ventaja sigue siendo positiva,
    y ``0.0`` si la ventaja ya es <= 0 sin coste de comisión (no hay ventaja que perder).
    """
    if gross.size == 0:
        return float("nan")
    num = float(np.mean(gross - itf * buys))
    den = float(np.mean(traded)) * 1e-4
    if num <= 0:
        return 0.0
    return float("inf") if den <= 0 else num / den


def summarize(
    top: bt.Portfolio,
    ref: bt.Portfolio,
    costs: bt.CostSpec,
    holds_days: float,
) -> dict[str, Any]:
    """Rotación, ventaja bruta/neta y break-even de una cartera frente a la equiponderada."""
    a, r = _arrays(top), _arrays(ref)
    n = int(a["gross"].size)
    out: dict[str, Any] = {"n_periods": n, "mean_hold_days": holds_days}
    if n == 0:
        return out
    ppy = DAYS_PER_YEAR / holds_days
    entries = [p.entry_date for p in top.periods]
    exc = a["gross"] - r["gross"]
    sd = float(np.std(exc, ddof=1)) if n > 1 else float("nan")
    se = sd / math.sqrt(n) if n > 1 else float("nan")
    steady = slice(1, None) if n > 1 else slice(0, None)  # sin la compra inicial
    out.update(
        periods_per_year=ppy,
        gross_top_per_period=float(np.mean(a["gross"])),
        gross_ref_per_period=float(np.mean(r["gross"])),
        gross_excess_per_period=float(np.mean(exc)),
        gross_excess_ann=float(np.mean(exc) * ppy),
        gross_excess_se_per_period=se,
        gross_excess_t=float(np.mean(exc) / se)
        if se and np.isfinite(se) and se > 0
        else float("nan"),
        turnover_oneway_per_rebalance=float(np.mean(a["traded"][steady]) / 2.0),
        turnover_oneway_per_year=float(np.mean(a["traded"][steady]) / 2.0 * ppy),
        turnover_oneway_ref_per_rebalance=float(np.mean(r["traded"][steady]) / 2.0),
        turnover_oneway_ref_per_year=float(np.mean(r["traded"][steady]) / 2.0 * ppy),
        mean_n_long=float(np.mean([p.n_long for p in top.periods])),
    )
    for regime in ("none", *costs.regimes):
        itf = np.zeros(n) if regime == "none" else _itf(costs, entries, regime)
        out[f"breakeven_vs_ref_bps/{regime}"] = breakeven_bps(
            a["gross"] - r["gross"], a["traded"] - r["traded"], a["buys"] - r["buys"], itf
        )
        out[f"breakeven_vs_cash_bps/{regime}"] = breakeven_bps(
            a["gross"], a["traded"], a["buys"], itf
        )
        for sc, bps in costs.bps_per_side.items():
            net_top = a["gross"] - bps * 1e-4 * a["traded"] - itf * a["buys"]
            net_ref = r["gross"] - bps * 1e-4 * r["traded"] - itf * r["buys"]
            out[f"net_excess_ann/{regime}/{sc}"] = float(np.mean(net_top - net_ref) * ppy)
            out[f"net_top_ann/{regime}/{sc}"] = float(np.mean(net_top) * ppy)
    return out


def run_mh3(
    panels: dict[int, pl.DataFrame],
    prices: pl.DataFrame,
    raw_prices: pl.DataFrame,
    signals: Sequence[str],
    costs: bt.CostSpec,
    spec: bt.BacktestSpec,
) -> pl.DataFrame:
    """Una fila por (horizonte, señal). ``panels``: por horizonte, filas fuera de muestra con
    ``company_id, date, entry_date`` y las señales (las fechas y el universo ya son los
    del horizonte). ``prices``: ``target.price_table``; ``raw_prices``: interim con volumen."""
    liq = bt.liquidity_table(raw_prices)
    rows: list[dict[str, Any]] = []
    spec = bt.BacktestSpec(
        min_names=spec.min_names, min_value_eur=spec.min_value_eur, n_groups=spec.n_groups,
        n_boot=0, seed=spec.seed, schemes=SCHEMES,
    )  # fmt: skip
    for h, panel in sorted(panels.items()):
        sched = spaced_schedule(panel, h)
        if sched.is_empty():
            continue
        pairs = (
            panel.join(sched, on=["date", "entry_date"], how="inner")
            .select("company_id", "date", "entry_date", "next_entry_date")
            .unique()
        )
        rets = bt.holding_returns(prices, pairs)
        holds = float(
            np.mean(
                [(b - a).days for a, b in sched.select("entry_date", "next_entry_date").iter_rows()]
            )
        )
        for sg in signals:
            ports = bt.build_portfolios(panel, sg, rets, liq, sched, spec, "primary")
            row = summarize(ports["long_top"], ports["equal_weight"], costs, holds)
            rows.append({"horizon": h, "signal": sg, **row})
    return pl.DataFrame(rows, infer_schema_length=None)
