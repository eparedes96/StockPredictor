"""Ganancia de potencia al ampliar el IBEX 35 al Mercado Continuo (solo precios; ADR 0036).

Reutiliza ``p1_0.run`` sin cambios de método. Tres universos, mismos precios de Yahoo, mismas
señales, horizontes y reglas de validación que el informe de P1-0:

* ``ibex``: miembros del IBEX 35 en cada fecha (composición de BME), como P1-0.
* ``continuo``: todo nombre con precio de Yahoo, miembro desde su primera sesión con precio hasta
  la última (o sin fin si sigue cotizando). Es el Continuo **conocido hoy** más las salidas del IBEX
  con precio: las empresas deslistadas que nunca estuvieron en el IBEX no están (sesgo de
  supervivencia mayor que el del IBEX).
* ``continuo_liquido``: ``continuo`` con filtro point-in-time de liquidez (mediana de 60 sesiones
  de precio sin ajustar de dividendos x volumen >= umbral). El umbral se fija antes de ver
  métricas y no se ajusta.
"""

# ruff: noqa: E501
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stockpredictor import horizons as horizons_cfg
from stockpredictor.evaluation import p1_0, power

LIQUIDITY_WINDOW = 60
LIQUIDITY_MIN_OBS = 48
LIQUIDITY_THRESHOLD_EUR = 1_000_000.0  # supuesto fijado a priori; sin ajuste posterior
SCENARIOS = ("ibex", "continuo", "continuo_liquido")


def load_combined_prices(
    raw_dir: Path, snapshots: list[str]
) -> tuple[pl.DataFrame, dict[str, str]]:
    """Concatena instantáneas de Yahoo (cada una verificada contra su manifiesto)."""
    frames, shas = [], {}
    for sid in snapshots:
        df, sha = p1_0.load_prices_verified(raw_dir, sid)
        frames.append(
            df.select("company_id", "ticker", "date", "adj_close", "close_split_adjusted", "volume")
        )
        shas[sid] = sha
    out = pl.concat(frames)
    dup = out.select(pl.struct("company_id", "date").is_duplicated().any()).item()
    if dup:
        raise ValueError("company_id repetido entre instantáneas")
    return out, shas


def listing_intervals(prices: pl.DataFrame) -> pl.DataFrame:
    """Intervalo ``[primera, última + 1 día)`` por empresa; sin fin si cotiza en la última sesión."""
    p = prices.filter(pl.col("adj_close").is_not_null() & (pl.col("adj_close") > 0))
    data_end: dt.date = p["date"].max()  # type: ignore[assignment]
    return (
        p.group_by("company_id")
        .agg(first=pl.col("date").min(), last=pl.col("date").max())
        .with_columns(
            valid_from=pl.col("first"),
            valid_to=pl.when(pl.col("last") >= data_end - dt.timedelta(days=7))
            .then(None)
            .otherwise(pl.col("last") + dt.timedelta(days=1)),
        )
        .select("company_id", "valid_from", "valid_to")
    )


def liquidity_eligible(
    prices: pl.DataFrame, prices_from: dt.date, threshold: float = LIQUIDITY_THRESHOLD_EUR
) -> pl.DataFrame:
    """Parejas ``company_id, date`` con mediana móvil de 60 sesiones de valor negociado >= umbral.

    Valor negociado = ``close_split_adjusted`` x ``volume`` (sin dividendos; el volumen de Yahoo
    puede no estar ajustado por splits, lo que sesga el valor en torno a cada split: no verificado).
    Solo usa datos hasta la fecha (rodante hacia atrás).
    """
    p = (
        prices.filter(pl.col("date") >= prices_from)
        .sort("company_id", "date")
        .with_columns(tv=pl.col("close_split_adjusted") * pl.col("volume"))
        .with_columns(
            med=pl.col("tv")
            .rolling_median(LIQUIDITY_WINDOW, min_samples=LIQUIDITY_MIN_OBS)
            .over("company_id")
        )
    )
    return p.filter(pl.col("med") >= threshold).select("company_id", "date")


@dataclass
class ScenarioResult:
    name: str
    res: p1_0.Results
    names_per_date: pl.DataFrame  # horizon, mean_members, mean_valid


def run_scenarios(
    prices: pl.DataFrame,
    ibex_intervals: pl.DataFrame,
    prices_from: dt.date,
    params: p1_0.Params,
    meta: dict[str, Any],
) -> list[ScenarioResult]:
    all_iv = listing_intervals(prices.filter(pl.col("date") >= prices_from))
    elig = liquidity_eligible(prices, prices_from)
    setups = {
        "ibex": (ibex_intervals, None),
        "continuo": (all_iv, None),
        "continuo_liquido": (all_iv, elig),
    }
    out = []
    for name in SCENARIOS:
        iv, el = setups[name]
        res = p1_0.run(prices, iv, prices_from, params, {**meta, "scenario": name}, eligible=el)
        cov = (
            res.coverage.group_by("horizon")
            .agg(mean_members=pl.col("mean_members").mean(), mean_valid=pl.col("mean_valid").mean())
            .sort("horizon")
        )
        out.append(ScenarioResult(name, res, cov))
    return out


def _f(x: object, nd: int = 3) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "-"
    return f"{x:.{nd}f}".replace(".", ",") if isinstance(x, float) else str(x)


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


LIMITS = """## 4. Limitaciones (leer antes de usar las cifras)
- **Sesgo de supervivencia mayor que en P1-0.** El Continuo es la lista de hoy (122 nombres en la \
página de Bolsamanía el 2026-11-29, 117 con precio en Yahoo tras la descarga) más las salidas del IBEX \
con precio. Faltan las empresas del Continuo que se deslistaron sin haber estado en el IBEX: no hay \
fuente gratuita de composición histórica del Continuo (BME no publica la serie; no verificado que otra \
lo haga). Por eso los RankIC medios del universo `continuo` (p. ej. momentum +0,06 a +0,10, baja \
volatilidad +0,08 a +0,11) **no son evidencia de señal**: tienen la firma del sesgo (solo entran las \
que sobrevivieron) y no se interpretan. Este informe mide dispersión (σ, MDE), no nivel.
- **Pertenencia al Continuo = vida con precio en Yahoo** (primera a última sesión). No es una composición \
oficial; empresas que pasaron a otro segmento o cotizan en varios no se distinguen.
- **Liquidez** (`continuo_liquido`): mediana de 60 sesiones de `close_split_adjusted` × `volume` ≥ 1 M€, \
umbral fijado antes de ver métricas. El volumen de Yahoo puede no estar ajustado por splits (no verificado).
- **Precios.** Un solo proveedor (Yahoo, `adj_close`), con los problemas ya conocidos (ADR 0033). Sin Bolsamanía \
en ningún universo, para que el antes y el después usen exactamente la misma fuente. El `ibex` de aquí \
difiere en milésimas de P1-0 (0,256 frente a 0,258 en h365) porque el calendario de sesiones es ahora la \
unión de más empresas.
- **Tickers.** 80 de 122 se resolvieron por la búsqueda de Yahoo y 42 por código candidato probado a mano; \
cinco candidatos dieron 404 en Yahoo y quedan fuera (CAM, CVA, ECR, ISE, URB; Ercros es una empresa activa, el código candidato será erróneo). La identidad (nombre largo de Yahoo) no se ha revisado empresa \
a empresa (`reviewed = false`; riesgo de ticker reutilizado, como GAM).
- **N_eff es el mismo** que en P1-0: depende de las fechas, no de los nombres.

## 5. Lectura
- Ampliar al Continuo baja el MDE, pero no lo lleva a 0,05 en ninguna variante: a h90 de 0,116 a 0,081 \
(todo el Continuo) o 0,107 (solo líquidas); a h365 de 0,256 a 0,188 o 0,227.
- La mejora viene de más nombres con poca liquidez: filtrando por liquidez, casi desaparece. Es la parte \
menos operable y la más sesgada por supervivencia.
- Aun con infinitos nombres, el MDE no baja de ~0,07 (h90) ni de ~0,17 (h365): lo limita `σ régimen` con N_eff \
fijo. Para 0,05 hace falta más historia o más mercados con ciclo distinto, no más nombres españoles.
- Regla del go/no-go 1 (ADR 0027): el MDE a h90 con el Continuo sigue > 0,05, así que la regla llevaría al IBEX a \
universo de validación técnica. **No se aplica todavía**: Enrique decide junto con el resultado de la historia anterior a 2006; este informe solo aporta el número.
"""


def _coverage_table(results: list[ScenarioResult], horizon: int) -> str:
    years: dict[int, dict[str, float]] = {}
    for sr in results:
        c = sr.res.coverage.filter(pl.col("horizon") == horizon)
        for r in c.iter_rows(named=True):
            years.setdefault(int(r["year"]), {})[sr.name] = float(r["mean_valid"])
    rows = [[str(y)] + [_f(v.get(n), 1) for n in SCENARIOS] for y, v in sorted(years.items())]
    return _table(["Año", *SCENARIOS], rows)


def render(results: list[ScenarioResult], meta: dict[str, Any], coverage_extra: str = "") -> str:
    params = results[0].res.meta["params"]
    ty = params["primary_train_years"]  # type: ignore[index]
    hs = [int(h) for h in params["horizons"]]  # type: ignore[index]
    cfg_primary = horizons_cfg.load().primary
    primary = cfg_primary if cfg_primary in hs else hs[0]
    rows: list[list[str]] = []
    rows_sig: list[list[str]] = []
    for sr in results:
        r = sr.res
        for s in r.summary.iter_rows(named=True):
            h = s["horizon"]
            c = sr.names_per_date.filter(pl.col("horizon") == h).row(0, named=True)
            sig = r.signals.filter((pl.col("horizon") == h) & (pl.col("train_years") == ty))
            perm = r.permutation.filter(pl.col("horizon") == h)
            sd = float(sig["sd_ic"].median())  # type: ignore[arg-type]
            sn = float(perm["sigma_null"].median())  # type: ignore[arg-type]
            sreg = max(sd * sd - sn * sn, 0.0) ** 0.5
            floor = power.mde_t(sreg, int(round(float(s["n_eff"]))))
            rows.append(
                [sr.name, f"h{h}", _f(c["mean_members"], 1), _f(c["mean_valid"], 1),
                 _f(float(s["n_eff"]), 0), _f(sd), _f(sn), _f(sreg), _f(s["mde_headline"]), _f(floor),
                 f"{_f(s['mde_min_signal'])} a {_f(s['mde_max_signal'])}",
                 _f(s["n_required"], 0), s["label"]]
            )  # fmt: skip
            for q in sig.iter_rows(named=True):
                rows_sig.append(
                    [sr.name, f"h{h}", q["signal"], _f(q["mean_ic_sub"], 4), _f(q["sd_ic"]),
                     _f(q["se"], 4), _f(q["mde_t"])]
                )  # fmt: skip
    out = [
        "# Ganancia de potencia con el Mercado Continuo (solo precios)",
        "**Resultados con sesgo de supervivencia, mayor en el Continuo que en el IBEX** "
        "(ver sección 4). Mismos precios de Yahoo, señales, horizontes, train mínimo "
        f"({ty} años), bloque reservado y reglas que P1-0 (`informe.md`). "
        f"Datos: {meta.get('prices_from')} a {meta.get('data_end')}; commit `{meta.get('commit')}`.",
        "",
        "## 1. Antes y después",
        "`σ` = desviación típica del RankIC entre fechas (mediana de los tres baselines); "
        "`σ azar` = la que daría solo el ruido de muestreo del corte transversal (permutación); "
        "`σ régimen` = √(σ² − σ azar²): variación del RankIC entre fechas que no depende de cuántos "
        "nombres haya. Ampliar nombres solo reduce `σ azar`.",
        "",
        _table(
            [
                "Universo",
                "H",
                "Miembros/fecha",
                "Con target",
                "N_eff",
                "σ",
                "σ azar",
                "σ régimen",
                "MDE titular",
                "MDE con infinitos nombres",
                "MDE por baseline",
                "N necesarias",
                "Etiqueta",
            ],
            rows,
        ),
        "",
        "## 2. RankIC y MDE por señal (train 8 años)",
        _table(
            ["Universo", "H", "Señal", "RankIC (sub.)", "σ", "Error típico", "MDE (t)"], rows_sig
        ),
        "",
    ]
    out += [
        "`MDE con infinitos nombres` = MDE con `σ azar = 0`, es decir, solo con `σ régimen` y el mismo "
        "N_eff: la mejor cota que puede dar añadir nombres del mismo mercado. Es una extrapolación "
        "sobre la descomposición de arriba (supone que el ruido de muestreo y el régimen son "
        "independientes), no una medida.",
        "",
        f"## 3. Nombres con target por año (h{primary})",
        _coverage_table(results, primary),
        "",
        LIMITS,
        coverage_extra,
    ]
    return "\n".join(out)


def write(
    results: list[ScenarioResult], meta: dict[str, Any], out_dir: Path, extra: str = ""
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    pl.concat(
        [sr.res.summary.with_columns(pl.lit(sr.name).alias("scenario")) for sr in results]
    ).write_csv(out_dir / "resumen.csv")
    pl.concat(
        [sr.res.signals.with_columns(pl.lit(sr.name).alias("scenario")) for sr in results]
    ).write_csv(out_dir / "rankic_mde.csv")
    pl.concat(
        [sr.res.n_eff.with_columns(pl.lit(sr.name).alias("scenario")) for sr in results]
    ).write_csv(out_dir / "n_eff.csv")
    pl.concat(
        [sr.res.coverage.with_columns(pl.lit(sr.name).alias("scenario")) for sr in results]
    ).write_csv(out_dir / "cobertura_por_anio.csv")
    (out_dir / "run.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf8")
    (out_dir / "informe.md").write_text(render(results, meta, extra), encoding="utf8")
