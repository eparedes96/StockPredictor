"""Alineación point-in-time de fundamentales (FS-3, ADR 0056).

Toda la lógica anti look-ahead de los fundamentales vive aquí (CLAUDE.md, regla 1 y 2):

* **Sesión siguiente.** ``available_at`` es una fecha sin hora. Una cifra vale desde la primera
  sesión *estrictamente posterior* a su ``available_at`` (``effective_date``); nunca el mismo día.
* **Versión conocida en cada fecha (ADR 0009).** En una fecha ``t`` solo cuentan las versiones con
  ``effective_date <= t``; una reexpresión entra desde su propio ``available_at``. La primera
  publicación se conserva como diagnóstico (``version_policy="first_release"``).
* **Fotografías por evento.** El conocimiento de una empresa solo cambia en las fechas efectivas
  de sus versiones. Para cada una se reconstruye la fotografía (última versión conocida de cada
  periodo y concepto) y todo se calcula sobre esa fotografía; el resultado pasa al panel por
  ``join_asof`` hacia atrás. Nada se une por ``period_end``.
* **TTM semestral.** Ancla = informe conocido de ``period_end`` más reciente. Ancla anual: la
  cifra anual. Ancla semestral: ``anual previo + semestre actual - mismo semestre previo``, solo si
  existen los tres periodos con la duración nominal (6 o 12 meses); si no, ``NaN`` y el estado
  ``insufficient_history``. Los periodos se casan por meses de calendario, no por día.
* **Ámbito.** Se calcula por ``consolidated`` e ``individual`` por separado y por fila se usa el
  consolidado si tiene informe vigente (no obsoleto); si no, el individual (``scope_fallback``).
  Nunca se mezclan ámbitos dentro de una fila.
* **Obsolescencia.** Si la fecha supera ``available_at`` del último informe más
  ``max_staleness_days`` (ADR 0051), los valores son ``NaN`` con estado ``stale``.
* **Nulos distintos.** Cada cantidad lleva su estado: ``ok``, ``not_applicable``,
  ``not_reported``, ``extraction_error``, ``insufficient_history`` o ``stale``.

El retraso conservador (ADR 0051) ya se aplicó al construir el interim (``available_at_estimated``);
esta capa no inventa fechas. Solo polars y numpy; sin pandas. La usan entrenamiento e inferencia.
"""

from __future__ import annotations

import datetime as dt
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

FLOW_CONCEPTS = (
    "revenue",
    "net_income",
    "pre_tax_income",
    "income_tax_expense",
    "depreciation_amortization",
    "operating_cash_flow",
)
STOCK_CONCEPTS = ("total_assets", "equity", "financial_debt", "cash")
SCOPES = ("consolidated", "individual")
VERSION_POLICIES = ("known_at", "first_release")
STATUS_OK = "ok"
STATUS_STALE = "stale"
STATUS_INSUFFICIENT = "insufficient_history"
KEY = ["company_id", "scope", "c"]
STATE_FLOW_COLS = [f"{c}_ttm" for c in FLOW_CONCEPTS] + [f"{c}_ttm_1y_ago" for c in FLOW_CONCEPTS]
STATE_STOCK_COLS = [f"{c}_t{k}" for c in STOCK_CONCEPTS for k in (0, 6, 12)]
STATE_STATUS_COLS = (
    [f"{c}_ttm_status" for c in FLOW_CONCEPTS]
    + [f"{c}_ttm_1y_ago_status" for c in FLOW_CONCEPTS]
    + [f"{c}_t0_status" for c in STOCK_CONCEPTS]
)
VALUE_COLS = STATE_FLOW_COLS + STATE_STOCK_COLS
META_COLS = [
    "report_period_start",
    "report_period_end",
    "report_period_type",
    "report_available_at",
    "report_available_at_estimated",
    "is_test_data",
]
OUTPUT_COLUMNS = [
    "company_id",
    "date",
    "scope_used",
    "scope_fallback",
    "has_report",
    "is_stale",
    "days_since_report",
    *META_COLS,
    *VALUE_COLS,
    *STATE_STATUS_COLS,
]


@dataclass(frozen=True)
class AlignParams:
    """Parámetros de la alineación. ``max_staleness_days`` viene firmado en el ADR 0051."""

    max_staleness_days: int
    version_policy: str = "known_at"
    allow_test_data: bool = False

    def __post_init__(self) -> None:
        if self.version_policy not in VERSION_POLICIES:
            raise ValueError(f"version_policy desconocida: {self.version_policy}")
        if self.max_staleness_days <= 0:
            raise ValueError("max_staleness_days debe ser positivo")


def load_params(
    version_policy: str = "known_at", allow_test_data: bool = False, config_dir: Path | None = None
) -> AlignParams:
    """Parámetros firmados (``phase2_signal.availability``); falla si el pre-registro falla."""
    from stockpredictor.evaluation import preregistration as pre

    block = pre.load_phase2(config_dir) if config_dir else pre.load_phase2()
    return AlignParams(
        max_staleness_days=int(block["availability"]["max_staleness_days"]),
        version_policy=version_policy,
        allow_test_data=allow_test_data,
    )


# --- Fechas efectivas ---------------------------------------------------------------------------


def effective_dates(available_at: pl.Series, sessions: list[dt.date]) -> pl.Series:
    """Primera sesión estrictamente posterior a cada ``available_at``; nulo si no hay ninguna.

    ``available_at`` no trae hora: se asume lo peor (publicada tras el cierre), de modo que una
    cifra nunca entra en la sesión de su propia fecha.
    """
    cal = pl.Series(sorted(set(sessions)), dtype=pl.Date)
    if cal.len() == 0:
        raise ValueError("hace falta al menos una sesión")
    days = cal.cast(pl.Int32).to_numpy()
    av = available_at.cast(pl.Int32).to_numpy().astype(float)  # nulos -> NaN
    idx = np.searchsorted(days, np.nan_to_num(av, nan=-1e9), side="right")
    ok = (~np.isnan(av)) & (idx < len(days))
    out = [cal[int(i)] if o else None for i, o in zip(idx, ok, strict=True)]
    return pl.Series(available_at.name, out, dtype=pl.Date)


# --- Versiones y fotografías --------------------------------------------------------------------

_PERIOD = ["period_start", "period_end", "period_type"]
_REQUIRED = [
    "company_id",
    "scope",
    "concept",
    "version",
    "value",
    "value_status",
    "available_at",
    "available_at_estimated",
    "is_test_data",
    *_PERIOD,
]


def _month_index(col: str) -> pl.Expr:
    return pl.col(col).dt.year().cast(pl.Int64) * 12 + pl.col(col).dt.month().cast(pl.Int64)


def prepare_versions(
    reported: pl.DataFrame, sessions: list[dt.date], params: AlignParams
) -> pl.DataFrame:
    """Versiones con fecha efectiva (``c``) y meses de calendario; descarta lo aún no vigente."""
    missing = [c for c in _REQUIRED if c not in reported.columns]
    if missing:
        raise ValueError(f"fundamentals_reported sin columnas: {missing}")
    if not params.allow_test_data and reported["is_test_data"].any():
        raise ValueError("datos de prueba en una alineación real (is_test_data); ADR 0017")
    concepts = [*FLOW_CONCEPTS, *STOCK_CONCEPTS]
    v = reported.filter(pl.col("concept").is_in(concepts))
    if params.version_policy == "first_release":
        v = v.filter(pl.col("version") == 0)
    v = v.select(_REQUIRED).with_columns(
        effective_dates(v["available_at"], sessions).alias("c"),
        _month_index("period_start").alias("start_m"),
        _month_index("period_end").alias("end_m"),
    )
    v = v.filter(pl.col("c").is_not_null()).with_columns(
        (pl.col("end_m") - pl.col("start_m") + 1).alias("dur_m")
    )
    return v


def snapshots(versions: pl.DataFrame) -> pl.DataFrame:
    """Para cada evento ``c`` de (empresa, ámbito): la última versión conocida de cada cifra.

    Solo entran versiones con ``effective_date <= c``; es el único punto donde se filtra por
    fecha, y el filtro es siempre "conocida a ``c``".
    """
    events = versions.select("company_id", "scope", "c").unique()
    keys = ["company_id", "scope", "c", "concept", *_PERIOD]
    cross = events.join(
        versions.rename({"c": "v_eff"}), on=["company_id", "scope"], how="inner"
    ).filter(pl.col("v_eff") <= pl.col("c"))
    return (
        cross.sort(*keys, "version")
        .group_by(keys, maintain_order=True)
        .last()
        .drop("v_eff")
        .sort(*keys)
    )


def _anchors(snap: pl.DataFrame) -> pl.DataFrame:
    """Informe más reciente (``period_end`` máximo) de cada fotografía, con su disponibilidad."""
    top = snap.group_by(KEY).agg(pl.col("end_m").max().alias("a_end_m"))
    rows = snap.join(top, on=KEY).filter(pl.col("end_m") == pl.col("a_end_m"))
    # Dos periodos con el mismo mes de cierre (cambio de ejercicio): manda el nominal.
    rows = rows.sort(*KEY, "dur_m", "period_start", descending=[False] * 3 + [True, True])
    first = (
        rows.group_by(KEY, maintain_order=True)
        .agg(
            pl.col("period_start").first(),
            pl.col("period_end").first(),
            pl.col("period_type").first(),
            pl.col("start_m").first(),
            pl.col("dur_m").first(),
            pl.col("end_m").first(),
        )
        .rename(
            {
                "period_start": "report_period_start",
                "period_end": "report_period_end",
                "period_type": "report_period_type",
                "start_m": "a_start_m",
                "dur_m": "a_dur_m",
                "end_m": "a_end_m",
            }
        )
    )
    # Disponibilidad del informe ancla: su primera publicación (versión 0) de ese periodo.
    pub = (
        snap.join(
            first.select(*KEY, "report_period_start", "report_period_end", "report_period_type"),
            left_on=[*KEY, *_PERIOD],
            right_on=[*KEY, "report_period_start", "report_period_end", "report_period_type"],
        )
        .group_by(KEY)
        .agg(
            pl.col("available_at").min().alias("report_available_at"),
            pl.col("available_at_estimated").any().alias("report_available_at_estimated"),
            pl.col("is_test_data").any().alias("is_test_data"),
        )
    )
    return first.join(pub, on=KEY)


def _nominal(df: pl.DataFrame) -> pl.DataFrame:
    """Marca los periodos de duración nominal (6 meses semestre, 12 anual)."""
    return df.with_columns(
        (
            ((pl.col("period_type") == "half_year") & (pl.col("dur_m") == 6))
            | ((pl.col("period_type") == "year") & (pl.col("dur_m") == 12))
        ).alias("nominal")
    )


def _lookup(snap: pl.DataFrame, concepts: tuple[str, ...], by_type: bool) -> pl.DataFrame:
    """Una fila por (empresa, ámbito, c, concepto, [tipo,] mes de cierre): la nominal."""
    keys = [*KEY, "concept", "end_m", *(["period_type"] if by_type else [])]
    sel = _nominal(snap.filter(pl.col("concept").is_in(list(concepts))))
    return (
        sel.sort(*keys, "nominal", "period_start", descending=[False] * len(keys) + [True, True])
        .unique(keys, keep="first", maintain_order=True)
        .select(*keys, "dur_m", "start_m", "value", "value_status")
    )


def _renamed(lk: pl.DataFrame, prefix: str, drop: list[str]) -> pl.DataFrame:
    keep = ["dur_m", "start_m", "value", "value_status"]
    return lk.drop(drop).rename({k: f"{prefix}_{k}" for k in keep})


def _combine_status(*cols: str) -> pl.Expr:
    """Prioridad de estados cuando una cifra sale de varios componentes."""
    anyof = lambda s: pl.any_horizontal(*[pl.col(c) == s for c in cols])  # noqa: E731
    return (
        pl.when(anyof("not_applicable"))
        .then(pl.lit("not_applicable"))
        .when(anyof(STATUS_INSUFFICIENT))
        .then(pl.lit(STATUS_INSUFFICIENT))
        .when(anyof("extraction_error"))
        .then(pl.lit("extraction_error"))
        .when(anyof("not_reported"))
        .then(pl.lit("not_reported"))
        .otherwise(pl.lit(STATUS_OK))
    )


def _ttm_long(snap: pl.DataFrame, anchors: pl.DataFrame) -> pl.DataFrame:
    """TTM por (fotografía, concepto) para los periodos de ``anchors`` (``a_*``).

    ``anchors`` lleva ``KEY``, ``a_type``, ``a_start_m``, ``a_end_m``. Devuelve ``KEY``,
    ``concept``, ``ttm`` y ``ttm_status``.
    """
    flows = _lookup(snap, FLOW_CONCEPTS, by_type=True)
    grid = anchors.join(pl.DataFrame({"concept": list(FLOW_CONCEPTS)}), how="cross")
    base = [*KEY, "concept"]

    def attach(df: pl.DataFrame, prefix: str, ptype: pl.Expr, end_m: pl.Expr) -> pl.DataFrame:
        df = df.with_columns(ptype.alias("_t"), end_m.alias("_e"))
        out = df.join(
            _renamed(flows, prefix, []),
            left_on=[*base, "_t", "_e"],
            right_on=[*base, "period_type", "end_m"],
            how="left",
        )
        return out.drop("_t", "_e")

    g = attach(grid, "cur", pl.col("a_type"), pl.col("a_end_m"))
    g = attach(g, "fy", pl.lit("year"), pl.col("a_start_m") - 1)
    g = attach(g, "prev", pl.lit("half_year"), pl.col("a_end_m") - 12)
    is_year = pl.col("a_type") == "year"
    has_cur = pl.col("cur_value_status").is_not_null()
    # Un componente ausente o fuera de duración nominal no permite TTM.
    year_ok = has_cur & (pl.col("cur_dur_m") == 12)
    half_ok = (
        has_cur
        & pl.col("fy_value_status").is_not_null()
        & pl.col("prev_value_status").is_not_null()
        & (pl.col("cur_dur_m") == 6)
        & (pl.col("fy_dur_m") == 12)
        & (pl.col("prev_dur_m") == 6)
        & (pl.col("prev_start_m") == pl.col("cur_start_m") - 12)
    )
    enough = pl.when(is_year).then(year_ok).otherwise(half_ok)
    ok_all = (
        pl.when(is_year)
        .then(pl.col("cur_value_status") == "ok")
        .otherwise(
            (pl.col("cur_value_status") == "ok")
            & (pl.col("fy_value_status") == "ok")
            & (pl.col("prev_value_status") == "ok")
        )
    )
    g = g.with_columns(
        pl.when(is_year)
        .then(pl.col("cur_value"))
        .otherwise(pl.col("fy_value") + pl.col("cur_value") - pl.col("prev_value"))
        .alias("_val"),
        enough.alias("_enough"),
        ok_all.alias("_ok"),
        *[
            pl.col(f"{p}_value_status").fill_null("missing").alias(f"_s_{p}")
            for p in ("cur", "fy", "prev")
        ],
    )
    # Un componente que no aplica o falla en el ancla anual solo mira la cifra anual.
    g = g.with_columns(
        pl.when(is_year).then(pl.col("_s_cur")).otherwise(pl.col("_s_fy")).alias("_s_fy"),
        pl.when(is_year).then(pl.col("_s_cur")).otherwise(pl.col("_s_prev")).alias("_s_prev"),
        pl.when(~pl.col("_enough"))
        .then(pl.lit(STATUS_INSUFFICIENT))
        .otherwise(pl.lit(STATUS_OK))
        .alias("_s_hist"),
    )
    g = g.with_columns(_combine_status("_s_cur", "_s_fy", "_s_prev", "_s_hist").alias("ttm_status"))
    # ``missing`` de un componente solo cuenta como falta de historia.
    g = g.with_columns(
        pl.when(
            (pl.col("ttm_status") == STATUS_OK)
            & pl.any_horizontal(
                pl.col("_s_cur") == "missing",
                pl.col("_s_fy") == "missing",
                pl.col("_s_prev") == "missing",
            )
        )
        .then(pl.lit(STATUS_INSUFFICIENT))
        .otherwise(pl.col("ttm_status"))
        .alias("ttm_status")
    )
    g = g.with_columns(
        pl.when(pl.col("ttm_status") == STATUS_OK).then(pl.col("_val")).otherwise(None).alias("ttm")
    )
    return g.select(*base, "ttm", "ttm_status")


def _stocks_long(snap: pl.DataFrame, anchors: pl.DataFrame) -> pl.DataFrame:
    """Saldos al cierre del ancla (``t0``), seis (``t6``) y doce (``t12``) meses antes."""
    stocks = _lookup(snap, STOCK_CONCEPTS, by_type=False)
    grid = anchors.join(pl.DataFrame({"concept": list(STOCK_CONCEPTS)}), how="cross")
    base = [*KEY, "concept"]
    for k in (0, 6, 12):
        rn = {"value": f"t{k}", "value_status": f"t{k}_status"}
        right = stocks.select(*base, "end_m", "value", "value_status").rename(rn)
        grid = grid.with_columns((pl.col("a_end_m") - k).alias("_e")).join(
            right, left_on=[*base, "_e"], right_on=[*base, "end_m"], how="left"
        )
        grid = grid.drop("_e")
    # Los saldos anteriores solo cuentan si están informados; el estado se exige al cierre.
    return grid.select(
        *base,
        "t0",
        pl.when(pl.col("t0_status").is_null())
        .then(pl.lit("not_reported"))
        .otherwise(pl.col("t0_status"))
        .alias("t0_status"),
        pl.when(pl.col("t6_status") == "ok").then(pl.col("t6")).alias("t6"),
        pl.when(pl.col("t12_status") == "ok").then(pl.col("t12")).alias("t12"),
    )


def _wide(long: pl.DataFrame, cols: dict[str, str], fmt: dict[str, str]) -> pl.DataFrame:
    """Pasa de largo (concepto) a ancho: ``fmt`` mapea columna larga -> plantilla de nombre."""
    out = long.select(KEY).unique()
    for concept in long["concept"].unique().sort().to_list():
        part = long.filter(pl.col("concept") == concept).select(
            *KEY, *[pl.col(src).alias(tpl.format(c=concept)) for src, tpl in fmt.items()]
        )
        out = out.join(part, on=KEY, how="left")
    return out


def build_state(versions: pl.DataFrame) -> pl.DataFrame:
    """Estado de cada (empresa, ámbito, evento): informe ancla, TTM y saldos conocidos a ``c``."""
    if versions.height == 0:
        return pl.DataFrame(schema=_state_schema())
    snap = snapshots(versions)
    anchors = _anchors(snap)
    base = anchors.select(
        *KEY,
        pl.col("report_period_type").alias("a_type"),
        "a_start_m",
        "a_end_m",
    )
    prev = base.with_columns(
        (pl.col("a_start_m") - 12).alias("a_start_m"), (pl.col("a_end_m") - 12).alias("a_end_m")
    )
    ttm = _wide(_ttm_long(snap, base), {}, {"ttm": "{c}_ttm", "ttm_status": "{c}_ttm_status"})
    ttm1 = _wide(
        _ttm_long(snap, prev), {}, {"ttm": "{c}_ttm_1y_ago", "ttm_status": "{c}_ttm_1y_ago_status"}
    )
    stk = _wide(
        _stocks_long(snap, base),
        {},
        {
            "t0": "{c}_t0",
            "t6": "{c}_t6",
            "t12": "{c}_t12",
            "t0_status": "{c}_t0_status",
        },
    )
    state = (
        anchors.select(*KEY, *META_COLS)
        .join(ttm, on=KEY, how="left")
        .join(ttm1, on=KEY, how="left")
        .join(stk, on=KEY, how="left")
    )
    return state.select(*KEY, *META_COLS, *VALUE_COLS, *STATE_STATUS_COLS).sort(*KEY)


def _state_schema() -> dict[str, Any]:
    schema: dict[str, Any] = {"company_id": pl.String, "scope": pl.String, "c": pl.Date}
    schema.update(
        {
            "report_period_start": pl.Date,
            "report_period_end": pl.Date,
            "report_period_type": pl.String,
            "report_available_at": pl.Date,
            "report_available_at_estimated": pl.Boolean,
            "is_test_data": pl.Boolean,
        }
    )
    schema.update(dict.fromkeys(VALUE_COLS, pl.Float64))
    schema.update(dict.fromkeys(STATE_STATUS_COLS, pl.String))
    return schema


# --- Unión al panel -----------------------------------------------------------------------------


def _asof_scope(
    keys: pl.DataFrame, state: pl.DataFrame, scope: str, max_stale: int
) -> pl.DataFrame:
    """Estado vigente a cada (empresa, fecha) en un ámbito, con la obsolescencia aplicada."""
    st = state.filter(pl.col("scope") == scope).drop("scope").sort("c")
    with warnings.catch_warnings():  # el orden ya está garantizado por la ordenación previa
        warnings.simplefilter("ignore")
        j = keys.sort("date").join_asof(
            st, left_on="date", right_on="c", by="company_id", strategy="backward"
        )
    has = pl.col("report_available_at").is_not_null()
    days = (pl.col("date") - pl.col("report_available_at")).dt.total_days()
    stale = has & (days > max_stale)
    j = j.with_columns(
        has.alias("has_report"),
        days.cast(pl.Int64).alias("days_since_report"),
        stale.alias("is_stale"),
    )
    nullify = [pl.when(stale).then(None).otherwise(pl.col(c)).alias(c) for c in VALUE_COLS]
    stale_status = [
        pl.when(stale).then(pl.lit(STATUS_STALE)).otherwise(pl.col(c)).alias(c)
        for c in STATE_STATUS_COLS
    ]
    return j.with_columns(*nullify, *stale_status).drop("c")


def align_fundamentals(
    reported: pl.DataFrame,
    keys: pl.DataFrame,
    sessions: list[dt.date],
    params: AlignParams,
) -> pl.DataFrame:
    """Fundamentales vigentes a cierre de cada (``company_id``, ``date``) de ``keys``.

    ``keys``: columnas ``company_id`` y ``date`` (fechas de decisión del panel). ``sessions``: el
    calendario de sesiones del mercado (de ``panel.sessions_table``), no solo las fechas de
    decisión: fija desde qué sesión vale cada publicación. Devuelve una fila por clave con
    ``OUTPUT_COLUMNS``; sin informe vigente, todo nulo con ``has_report = False``.
    """
    if not {"company_id", "date"} <= set(keys.columns):
        raise ValueError("keys necesita company_id y date")
    k = keys.select("company_id", "date").unique()
    state = build_state(prepare_versions(reported, sessions, params))
    per = {s: _asof_scope(k, state, s, params.max_staleness_days) for s in SCOPES}
    cons, ind = per["consolidated"], per["individual"]
    join_keys = ["company_id", "date"]
    ind = ind.rename({c: f"i_{c}" for c in ind.columns if c not in join_keys})
    j = cons.join(ind, on=join_keys, how="left")
    fresh_c = pl.col("has_report") & ~pl.col("is_stale")
    fresh_i = pl.col("i_has_report") & ~pl.col("i_is_stale")
    use_c = fresh_c
    use_i = ~fresh_c & fresh_i
    cols = ["days_since_report", *META_COLS, *VALUE_COLS, *STATE_STATUS_COLS]
    pick = [pl.when(use_i).then(pl.col(f"i_{c}")).otherwise(pl.col(c)).alias(c) for c in cols]
    out = j.with_columns(
        pl.when(use_c)
        .then(pl.lit("consolidated"))
        .when(use_i)
        .then(pl.lit("individual"))
        .otherwise(None)
        .alias("scope_used"),
        use_i.alias("scope_fallback"),
        (pl.col("has_report") | pl.col("i_has_report")).alias("has_report_any"),
        (~use_c & ~use_i & (pl.col("is_stale") | pl.col("i_is_stale"))).alias("is_stale_any"),
        *pick,
    )
    # Sin ningún ámbito vigente se muestra el estado obsoleto del consolidado (o del individual)
    # solo en las columnas de diagnóstico; los valores ya están anulados por ``_asof_scope``.
    out = out.with_columns(
        pl.col("has_report_any").alias("has_report"), pl.col("is_stale_any").alias("is_stale")
    )
    return out.select(OUTPUT_COLUMNS).sort(*join_keys)
