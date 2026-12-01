# ruff: noqa: E501
"""Ejecución, informe y registro de MH-3 (costes y rotación por horizonte)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stockpredictor import horizons as horizons_cfg
from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation import mh3, p1_0, windows
from stockpredictor.evaluation import panel as pn
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_signed
from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.interim import prices as ip
from stockpredictor.transform import target
from stockpredictor.transform.panel import sessions_table

CODE_VERSION = "mh3.1"
SIGNALS = ("reversal_1m", "low_vol_60", "momentum_12_1")
SIGNAL_NAMES = {
    "reversal_1m": "reversión 1m", "low_vol_60": "baja volatilidad 60",
    "momentum_12_1": "momentum 12-1",
}  # fmt: skip
TRAIN_YEARS = 8  # el titular de P1-0 y MH-2


def _f(v: Any, nd: int = 2) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "n/d"
    return f"{v:.{nd}f}"


def _pct(v: Any, nd: int = 1) -> str:
    return "n/d" if v is None or not np.isfinite(v) else f"{100 * v:.{nd}f} %"


def _be(v: Any) -> str:
    if v is None:
        return "n/d"
    if v == float("inf"):
        return "sin límite"
    return "0 (sin ventaja)" if v <= 0 else f"{v:.0f}"


def oos_panels(
    raw: pl.DataFrame,
    intervals: pl.DataFrame,
    prices_from: dt.date,
    params: p1_0.Params,
    horizons: tuple[int, ...],
) -> dict[int, pl.DataFrame]:
    """Panel por horizonte restringido a la ventana fuera de muestra (reserva sin tocar)."""
    clean = pn.clean_prices(raw.filter(pl.col("date") >= prices_from))
    sessions = sessions_table(clean)
    signals = pn.signal_table(clean, sessions)
    out: dict[int, pl.DataFrame] = {}
    for h in horizons:
        panel = pn.build_panel(signals, sessions, intervals, h, params.frequency[h])
        dec = p1_0._decisions(panel)
        b = windows.oos_bounds(
            sessions, dec, prices_from=prices_from, train_years=TRAIN_YEARS,
            embargo_sessions=params.embargo_sessions, final_test_years=params.final_test_years,
        )  # fmt: skip
        out[h] = windows.in_oos(panel, b)
    return out


def render_report(res: pl.DataFrame, meta: dict[str, Any], costs: bt.CostSpec) -> str:
    sc = list(costs.bps_per_side)
    out = [
        "# MH-3: costes y rotación por horizonte (IBEX, solo precios)",
        "",
        f"**Etiquetas obligatorias: {bt.SURVIVORSHIP_TAG}; costes = {bt.ASSUMPTION_TAG}; descriptivo, sin contraste ni selección.** "
        "Investigación cuantitativa, no es una recomendación de inversión.",
        "",
        f"Interim `{meta['interim_hash']}`; configuración `{meta['config_hash']}`; commit `{meta.get('git_commit')}`. "
        "Test final: **no abierto** (reserva global de 3 años intacta, ADR 0021). Reglas sin entrenar: sin hashes de modelo ni presupuesto de trials.",
        "",
        "## Qué mide",
        "",
        "- Cartera: **tercil alto, solo largos, equiponderada**; tenencia = el horizonte (rebalanceo cada `N` días naturales entre entradas, sin solape; la tenencia real media figura en la tabla). Referencia: equiponderada del universo elegible con el mismo calendario.",
        "- Ventana: fuera de muestra del walk-forward (train 8 años, embargo 5 sesiones, reserva final apartada), la de P1-0 y MH-2. Liquidez pre-registrada (1 M EUR, filas sin volumen pasan marcadas).",
        f"- Costes: {', '.join(f'{k} {v:g} pb' for k, v in costs.bps_per_side.items())} por lado sobre el nominal negociado más ITF 0,2 % en compras (`epoch` desde {costs.itf_from}, `today` en todo el histórico). ITF verificado solo en fuentes secundarias (ADR 0047, `docs/limitaciones.md`); no se han verificado los pb.",
        "- **Break-even** = pb por lado a los que la media por periodo de (cartera − equiponderada) se anula (o la de la cartera frente a efectivo). Es lineal en el coste; la rotación de la referencia se descuenta. Retorno bruto de dividendos, sin préstamo ni impacto.",
        "- **Lectura.** Con `n` periodos pequeños (h365 ≈ 1 por año) la ventaja bruta rara vez se distingue de cero (`t` en la tabla); un break-even solo informa del colchón si `|t| ≥ 2`. Ninguna celda es evidencia de señal; el RankIC sigue no concluyente (MDE ≥ 0,068).",
        "",
    ]
    sig = int((res["gross_excess_t"].abs() >= mh3.T_MIN).sum())
    out += [
        f"**Resumen.** Ventaja bruta con |t| ≥ {mh3.T_MIN:g} en {sig} de {res.height} celdas; "
        "el break-even de la columna `sin ITF` es el cuadro de salida (pb por lado a los que cada horizonte pierde la ventaja bruta; "
        "los escenarios pre-registrados son 10, 25 y 50).",
        "",
        "## Rotación y ventaja bruta", "",
        "| h | señal | n | tenencia media (d) | rotación anual (cartera / ref.) | ventaja bruta anual | t | break-even sin ITF (pb) | epoch | today |",
        "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in res.sort("horizon", "signal").iter_rows(named=True):
        out.append(
            f"| {r['horizon']} | {SIGNAL_NAMES[r['signal']]} | {r['n_periods']} | {_f(r['mean_hold_days'], 0)} "
            f"| {_f(r['turnover_oneway_per_year'])} / {_f(r['turnover_oneway_ref_per_year'])} "
            f"| {_pct(r['gross_excess_ann'])} | {_f(r['gross_excess_t'])} "
            f"| {_be(r['breakeven_vs_ref_bps/none'])} | {_be(r['breakeven_vs_ref_bps/epoch'])} | {_be(r['breakeven_vs_ref_bps/today'])} |"
        )
    out += ["", "## Ventaja neta anual sobre la equiponderada (supuesto)", "",
        "| h | señal | bruta | epoch " + " / ".join(sc) + " | today " + " / ".join(sc) + " |",
        "|---|---|---|---|---|"]  # fmt: skip
    for r in res.sort("horizon", "signal").iter_rows(named=True):
        ep = " / ".join(_pct(r[f"net_excess_ann/epoch/{k}"]) for k in sc)
        td = " / ".join(_pct(r[f"net_excess_ann/today/{k}"]) for k in sc)
        out.append(
            f"| {r['horizon']} | {SIGNAL_NAMES[r['signal']]} | {_pct(r['gross_excess_ann'])} | {ep} | {td} |"
        )
    out += ["", "## Break-even de la cartera frente a efectivo (pb por lado)", "",
        "| h | señal | retorno bruto anual cartera | sin ITF | epoch | today |", "|---|---|---|---|---|---|"]  # fmt: skip
    for r in res.sort("horizon", "signal").iter_rows(named=True):
        out.append(
            f"| {r['horizon']} | {SIGNAL_NAMES[r['signal']]} | {_pct(r['gross_top_per_period'] * r['periods_per_year'])} "
            f"| {_be(r['breakeven_vs_cash_bps/none'])} | {_be(r['breakeven_vs_cash_bps/epoch'])} | {_be(r['breakeven_vs_cash_bps/today'])} |"
        )
    out += [
        "",
        "## Lo que no se puede concluir",
        "",
        "- Los costes son supuestos (pb sin dato de bróker; ITF por fuentes secundarias y aplicado a todas las compras, cota conservadora). No hay impacto por tamaño, préstamo, financiación ni retenciones.",
        "- Pocos periodos y retornos de periodos adyacentes dependientes del régimen de mercado: el error típico de la ventaja es grande, sobre todo a h182 y h365.",
        "- Sesgo de supervivencia del universo y exclusión de nombres sin precio: favorecen a la cartera. Ningún coste lo corrige.",
        f'- 4 horizontes × {len(SIGNALS)} señales × escenarios sin corrección por familia; es descriptivo. La condición de ADR 0050 para entrenar h30 y h182 ("MH-3 no anula la ventaja") se lee en la tabla, no la decide este informe.',
        "",
    ]
    return "\n".join(out)


def run_mh3(
    interim_dir: Path,
    out_dir: Path,
    config_dir: Path = CONFIG_DIR,
    now: dt.date | None = None,
) -> Path:
    from stockpredictor.evaluation import mh2
    from stockpredictor.universe import membership

    pre = load_signed(config_dir)
    inter = json.loads((interim_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    raw = pl.read_parquet(interim_dir / ip.PRICES_FILE)
    if "is_test_data" in raw.columns:
        raw = raw.filter(~pl.col("is_test_data"))
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    params = mh2.params(0, 0)
    costs = bt.CostSpec.from_preregistered(pre)
    liq = pre["vertical_cut"]["liquidity"]
    spec = bt.BacktestSpec(
        min_names=int(pre["min_names_per_date_rankic"]), min_value_eur=float(liq["min_value_eur"])
    )
    hz = horizons_cfg.load(config_dir)
    panels = oos_panels(raw, intervals, membership.prices_from(), params, hz.modelable)
    res = mh3.run_mh3(panels, target.price_table(raw), raw, SIGNALS, costs, spec)
    cfg = {
        "code_version": CODE_VERSION, "horizons": list(hz.modelable), "signals": list(SIGNALS),
        "costs": pre["vertical_cut"]["costs"], "liquidity": liq, "train_years": TRAIN_YEARS,
        "frequency": {str(k): v for k, v in params.frequency.items()}, "schemes": list(mh3.SCHEMES),
    }  # fmt: skip
    chash = hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:16]
    meta = {
        "interim_hash": inter["interim_hash"], "prices_sha256": sha256_file(interim_dir / ip.PRICES_FILE),
        "config_hash": chash, "git_commit": p1_0._git_commit(),
        "date": (now or dt.datetime.now(dt.UTC).date()).isoformat(), "final_test_opened": False,
        "survivorship_bias": True, "costs_label": bt.ASSUMPTION_TAG,
    }  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    res.write_csv(out_dir / "resultados.csv")
    (out_dir / "run.json").write_text(
        json.dumps({"meta": meta, "config": cfg}, indent=2, sort_keys=True, default=str),
        encoding="utf8",
    )
    (out_dir / "informe.md").write_text(render_report(res, meta, costs), encoding="utf8")
    return out_dir
