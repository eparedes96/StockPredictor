"""Universo elegible del Mercado Continuo por liquidez point-in-time (CO-1, ADR 0053).

No hay composición histórica gratuita del Continuo (CO-0). La pertenencia en cada fecha la da una
regla mecánica y datada: la empresa tiene fila de precio ese día y la mediana de las últimas
``window_sessions`` sesiones de ``close_split_adjusted x volume`` es >= ``threshold_eur``. La regla
solo mira hacia atrás. Conserva el sesgo de supervivencia (las deslistadas sin precio gratuito no
están) y se etiqueta "sesgo de supervivencia reforzado".
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl
import yaml

CONFIG_PATH = Path(__file__).resolve().parents[3] / "configs" / "indices" / "continuo.yaml"
DEPARTED_STATUSES = ("ABSORBED", "LIQUIDATION", "EXTINGUISHED", "DELISTED_NOTE")

# Valores del ADR 0036; ``load_config`` lee los mismos de ``continuo.yaml`` y un test los compara.
LIQUIDITY_WINDOW = 60
LIQUIDITY_MIN_OBS = 48
LIQUIDITY_THRESHOLD_EUR = 1_000_000.0


@dataclass(frozen=True)
class LiquidityRule:
    window: int = LIQUIDITY_WINDOW
    min_obs: int = LIQUIDITY_MIN_OBS
    threshold_eur: float = LIQUIDITY_THRESHOLD_EUR


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    cfg = yaml.safe_load(path.read_text(encoding="utf8"))
    for key in ("id", "survivorship_label", "liquidity", "prices_from", "price_sources"):
        if cfg.get(key) in (None, ""):
            raise ValueError(f"{path}: falta {key}")
    return cfg  # type: ignore[no-any-return]


def rule_from_config(cfg: dict[str, Any]) -> LiquidityRule:
    liq = cfg["liquidity"]
    return LiquidityRule(
        int(liq["window_sessions"]), int(liq["min_observations"]), float(liq["threshold_eur"])
    )


def listing_intervals(prices: pl.DataFrame) -> pl.DataFrame:
    """Intervalo ``[primera, última + 1 día)`` por empresa; sin fin si sigue cotizando."""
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


def eligibility_intervals(eligible: pl.DataFrame, session_dates: list[dt.date]) -> pl.DataFrame:
    """Intervalos ``company_id, valid_from, valid_to``: rachas de sesiones consecutivas elegibles.

    ``valid_to`` es la primera sesión posterior a la racha (nulo si llega a la última sesión), de
    modo que ``valid_from <= t < valid_to`` equivale a "elegible en la sesión ``t``" para toda
    sesión ``t`` del calendario. Sirve para que el esqueleto del panel (``transform.panel``) use la
    regla de liquidez como pertenencia (ADR 0053).
    """
    cal = pl.DataFrame({"date": sorted(set(session_dates))}).with_row_index("si")
    nxt = cal.select(pl.col("si").alias("si_next"), pl.col("date").alias("next_date"))
    e = eligible.join(cal, on="date", how="inner").sort("company_id", "si")
    e = e.with_columns(
        run=(pl.col("si").diff().over("company_id").fill_null(0) != 1).cum_sum().over("company_id")
    )
    runs = e.group_by("company_id", "run").agg(
        valid_from=pl.col("date").min(), last_si=pl.col("si").max()
    )
    return (
        runs.with_columns(si_next=pl.col("last_si") + 1)
        .join(nxt, on="si_next", how="left")
        .select("company_id", "valid_from", pl.col("next_date").alias("valid_to"))
        .sort("company_id", "valid_from")
    )


def traded_value_median(
    prices: pl.DataFrame, prices_from: dt.date, rule: LiquidityRule | None = None
) -> pl.DataFrame:
    """``company_id, date, tv_median``: mediana móvil hacia atrás del valor negociado.

    Valor negociado = ``close_split_adjusted x volume`` (EUR nominales; el volumen de Yahoo puede no
    estar ajustado por splits, no verificado). Sin volumen (Bolsamanía) la mediana es nula.
    """
    rule = rule or LiquidityRule()
    return (
        prices.filter(pl.col("date") >= prices_from)
        .sort("company_id", "date")
        .with_columns(tv=pl.col("close_split_adjusted") * pl.col("volume"))
        .with_columns(
            tv_median=pl.col("tv")
            .rolling_median(rule.window, min_samples=rule.min_obs)
            .over("company_id")
        )
        .select("company_id", "date", "tv_median")
    )


def liquidity_eligible(
    prices: pl.DataFrame,
    prices_from: dt.date,
    threshold: float = LIQUIDITY_THRESHOLD_EUR,
    rule: LiquidityRule | None = None,
) -> pl.DataFrame:
    """Parejas ``company_id, date`` elegibles: fila de precio ese día y mediana >= umbral."""
    rule = rule or LiquidityRule(threshold_eur=threshold)
    tvm = traded_value_median(prices, prices_from, rule)
    return tvm.filter(pl.col("tv_median") >= rule.threshold_eur).select("company_id", "date")


def year_end_counts(prices: pl.DataFrame, eligible: pl.DataFrame, years: list[int]) -> pl.DataFrame:
    rows = []
    for y in years:
        d = dt.date(y, 6, 30)
        # Última sesión con precio en la propia empresa hasta d (ventana de 7 días)
        priced = (
            prices.filter((pl.col("date") <= d) & (pl.col("date") > d - dt.timedelta(days=7)))
            .select("company_id")
            .unique()
        )
        with_volume = (
            prices.filter(
                (pl.col("date") <= d)
                & (pl.col("date") > d - dt.timedelta(days=7))
                & pl.col("volume").is_not_null()
            )
            .select("company_id")
            .unique()
        )
        el = (
            eligible.filter((pl.col("date") <= d) & (pl.col("date") > d - dt.timedelta(days=7)))
            .select("company_id")
            .unique()
        )
        rows.append(
            {
                "year": y,
                "priced": priced.height,
                "with_volume": with_volume.height,
                "eligible": el.height,
            }
        )
    return pl.DataFrame(rows)


def ibex_capture(
    eligible: pl.DataFrame, prices: pl.DataFrame, members_by_year: dict[int, list[str]]
) -> pl.DataFrame:
    """Contraste de la regla con la única composición conocida (IBEX): ¿captura a sus miembros?"""
    rows = []
    for y, members in sorted(members_by_year.items()):
        d = dt.date(y, 6, 30)
        win = (pl.col("date") <= d) & (pl.col("date") > d - dt.timedelta(days=7))
        priced = set(prices.filter(win)["company_id"])
        el = set(eligible.filter(win)["company_id"])
        m = set(members)
        rows.append(
            {
                "year": y,
                "ibex_members": len(m),
                "ibex_priced": len(m & priced),
                "ibex_eligible": len(m & el),
                "eligible_total": len(el),
                "eligible_not_ibex": len(el - m),
            }
        )
    return pl.DataFrame(rows)


def exits_by_year(prices: pl.DataFrame) -> pl.DataFrame:
    """Empresas con precio cuya serie termina antes del final de los datos, por año."""
    p = prices.filter(
        pl.col("close_split_adjusted").is_not_null() | pl.col("close_raw").is_not_null()
    )
    data_end: dt.date = p["date"].max()  # type: ignore[assignment]
    last = p.group_by("company_id").agg(last=pl.col("date").max())
    gone = last.filter(pl.col("last") < data_end - dt.timedelta(days=7))
    return (
        gone.with_columns(year=pl.col("last").dt.year())
        .group_by("year")
        .agg(exits_with_price=pl.len())
        .sort("year")
    )


def issuer_bias(issuers: pl.DataFrame) -> dict[str, Any]:
    """Cuántos emisores del IPP marcados como salida tienen precio gratuito localizado.

    Cota: el IPP no fecha la salida, así que no se puede repartir por año; solo se cuenta el total.
    """
    eq = (
        issuers.filter(pl.col("category") == "equity_candidate")
        .with_columns(
            has_y=pl.col("yahoo_symbol").fill_null("") != "",
            has_b=pl.col("bolsamania_prices").fill_null("") == "yes",
            gone=pl.col("ipp_status").is_in(DEPARTED_STATUSES),
        )
        .group_by("issuer_id")  # un NIF puede repetirse por taxonomía
        .agg(pl.col("has_y").any(), pl.col("has_b").any(), pl.col("gone").any())
    )
    gone = eq.filter(pl.col("gone"))
    has_y = pl.col("has_y")
    has_b = pl.col("has_b")
    out: dict[str, Any] = {
        "equity_candidates": eq.height,
        "with_yahoo": eq.filter(has_y).height,
        "with_bolsamania_only": eq.filter(~has_y & has_b).height,
        "without_price": eq.filter(~has_y & ~has_b).height,
        "departed_total": gone.height,
        "departed_with_yahoo": gone.filter(has_y).height,
        "departed_with_bolsamania_only": gone.filter(~has_y & has_b).height,
        "departed_without_price": gone.filter(~has_y & ~has_b).height,
    }
    out["departed_without_price_pct"] = (  # type: ignore[assignment]
        round(100.0 * out["departed_without_price"] / out["departed_total"], 1)
        if out["departed_total"]
        else None
    )
    return out
