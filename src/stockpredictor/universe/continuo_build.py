# ruff: noqa: E501
"""Construye el universo del Continuo (CO-1): ``eligible.parquet``, manifiesto e informe de sesgo."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.universe import continuo as co
from stockpredictor.universe import membership

REPO_ROOT = Path(__file__).resolve().parents[3]
ELIGIBLE_FILE = "eligible.parquet"
ELIGIBLE_COLUMNS = {"company_id": pl.String, "date": pl.Date}


def _commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=REPO_ROOT
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _f(x: Any) -> str:
    return "-" if x is None else str(x).replace(".", ",")


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def build(interim_dir: Path, out_dir: Path, issuers_csv: Path | None = None) -> dict[str, Any]:
    """Lee el interim de precios, escribe ``eligible.parquet`` y devuelve el resumen."""
    cfg = co.load_config()
    rule = co.rule_from_config(cfg)
    prices_from = cfg["prices_from"]
    prices = pl.read_parquet(interim_dir / "prices_daily.parquet")
    eligible = co.liquidity_eligible(prices, prices_from, rule=rule).sort("company_id", "date")
    if eligible.is_empty():
        raise ValueError("el universo elegible está vacío")
    out_dir.mkdir(parents=True, exist_ok=True)
    eligible.write_parquet(out_dir / ELIGIBLE_FILE)

    years = list(range(prices_from.year, int(prices["date"].max().year) + 1))  # type: ignore[union-attr]
    counts = co.year_end_counts(prices, eligible, years)
    events = membership.load_events()
    cmap = membership.load_code_map()
    members = {
        y: membership.members_at(dt.date(y, 6, 30), events=events, code_map=cmap)
        for y in years
        if dt.date(y, 6, 30) >= membership.usable_from()
    }
    capture = co.ibex_capture(eligible, prices, members)
    exits = co.exits_by_year(prices)
    issuers = pl.read_csv(
        issuers_csv or REPO_ROOT / co.load_config()["issuers_reference"],
        schema_overrides={"ipp_status": pl.String, "bolsamania_prices": pl.String},
    )
    bias = co.issuer_bias(issuers)
    src = prices.group_by("source").agg(companies=pl.col("company_id").n_unique())
    no_volume = (
        prices.group_by("company_id")
        .agg(nv=pl.col("volume").is_not_null().sum())
        .filter(pl.col("nv") == 0)
        .height
    )
    summary: dict[str, Any] = {
        "id": cfg["id"],
        "survivorship_label": cfg["survivorship_label"],
        "rule": {
            "window": rule.window,
            "min_obs": rule.min_obs,
            "threshold_eur": rule.threshold_eur,
        },
        "prices_from": prices_from.isoformat(),
        "data_end": str(prices["date"].max()),
        "interim_dir": interim_dir.name,
        "companies_with_price": prices["company_id"].n_unique(),
        "companies_without_volume": no_volume,
        "companies_ever_eligible": eligible["company_id"].n_unique(),
        "eligible_rows": eligible.height,
        "companies_by_source": {r["source"]: r["companies"] for r in src.iter_rows(named=True)},
        "issuer_bias": bias,
        "commit": _commit(),
        "eligible_sha256": _sha(out_dir / ELIGIBLE_FILE),
        "config_sha256": _sha(co.CONFIG_PATH),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf8"
    )
    summary["_tables"] = {"counts": counts, "capture": capture, "exits": exits}
    return summary


def render_report(s: dict[str, Any]) -> str:
    t = s["_tables"]
    b = s["issuer_bias"]
    counts: pl.DataFrame = t["counts"]
    cap: pl.DataFrame = t["capture"]
    exits: pl.DataFrame = t["exits"]
    r = s["rule"]
    head = f"""# CO-1: universo elegible del Mercado Continuo por liquidez

**Etiqueta obligatoria de todo resultado en este universo: {s["survivorship_label"]}.**

- Regla (ADR 0053, cantidades del ADR 0036 fijadas antes de ver métricas): fila de precio ese día y \
mediana de {r["window"]} sesiones (mínimo {r["min_obs"]}) de `close_split_adjusted` × `volume` ≥ \
{r["threshold_eur"]:,.0f} EUR nominales, solo con datos hasta la fecha.
- Datos: interim `{s["interim_dir"]}`, {s["prices_from"]} a {s["data_end"]}. Empresas con precio: \
{s["companies_with_price"]} ({", ".join(f"{k}: {v}" for k, v in sorted(s["companies_by_source"].items()))}). \
Sin volumen (nunca elegibles): {s["companies_without_volume"]}. Alguna vez elegibles: \
{s["companies_ever_eligible"]}. Filas elegibles: {s["eligible_rows"]}.
- Reproducibilidad: `eligible.parquet` sha256 `{s["eligible_sha256"][:16]}…`, commit `{s["commit"][:10]}`.
"""
    t1 = _table(
        ["Año (30 jun)", "Con precio", "Con volumen", "Elegibles"],
        [
            [str(x["year"]), str(x["priced"]), str(x["with_volume"]), str(x["eligible"])]
            for x in counts.iter_rows(named=True)
        ],
    )
    t2 = _table(
        ["Año (30 jun)", "Miembros IBEX (BME)", "Con precio", "Elegibles", "Elegibles total", "Elegibles no IBEX"],
        [
            [str(x["year"]), str(x["ibex_members"]), str(x["ibex_priced"]), str(x["ibex_eligible"]),
             str(x["eligible_total"]), str(x["eligible_not_ibex"])]
            for x in cap.iter_rows(named=True)
        ],
    )  # fmt: skip
    t3 = _table(
        ["Año de la última sesión", "Salidas con serie de precio"],
        [[str(x["year"]), str(x["exits_with_price"])] for x in exits.iter_rows(named=True)],
    )
    return f"""{head}
## 1. Cuántos valores entran por año
{t1}

## 2. Contraste con la única composición conocida (IBEX 35)
La regla no sustituye a una composición, pero se puede medir cuántos miembros reales del IBEX captura \
(columna "Elegibles" frente a "Con precio"). Los elegibles que no son IBEX son el resto del Continuo líquido.

{t2}

## 3. Sesgo de supervivencia reforzado
Salidas visibles en las series de precio (empresas cuya serie termina antes del final de los datos), por año:

{t3}

Emisores del IPP de la CNMV (`data/reference/ipp_issuers.csv`, CO-0): {b["equity_candidates"]} candidatos a acción; \
{b["with_yahoo"]} con serie de Yahoo, {b["with_bolsamania_only"]} solo con Bolsamanía (sin volumen: no pueden \
pasar la regla) y {b["without_price"]} sin precio localizado. De los {b["departed_total"]} marcados como \
salida (absorbidos, en liquidación, extinguidos o dados de baja), **{b["departed_without_price"]} \
({_f(b["departed_without_price_pct"])} %) no tienen precio gratuito localizado** (cota superior: CO-0 da 19 a 22 según cómo se cuenten los ambiguos y las sucesoras), {b["departed_with_bolsamania_only"]} solo \
Bolsamanía y {b["departed_with_yahoo"]} Yahoo. El IPP no fecha la salida, así que ese porcentaje no se puede repartir por año.

**Lectura.** El universo contiene la mejor aproximación gratuita a "valores negociables con volumen" en cada \
fecha, pero faltan las deslistadas sin precio (de las salidas visibles en el IPP, el porcentaje de arriba no tiene precio; es una cota, no una medida del total). \
Eso favorece a los supervivientes: los RankIC medios del universo no se interpretan como señal y todo resultado \
lleva la etiqueta de arriba.

## 4. Límites sin verificar
- Que el volumen de Yahoo esté ajustado por splits (el valor negociado puede quedar distorsionado en torno a cada split).
- Que cada serie de Yahoo sea la misma empresa durante todo el historial (reutilización de tickers).
- Umbral nominal en EUR sin ajustar por inflación; el universo líquido de 2000 es mucho menor que el de 2018.
- Los 347 saltos de cierre sin clasificar del interim no afectan a la elegibilidad, pero sí al target de esas empresas.
"""


def write_report(s: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "informe.md"
    path.write_text(render_report(s), encoding="utf8")
    return path
