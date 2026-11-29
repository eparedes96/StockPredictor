"""Target único del panel (CV-2, ADR 0040): ``y``, ``y_med`` e ``y_cs`` con su procedencia.

* ``y = ln(P_{t+1+N} / P_{t+1})``: entrada al cierre de la sesión siguiente a ``t``; ``N`` en días
  naturales (ADR 0005). El precio sale de ``adj_close`` y, si falta en alguno de los dos extremos,
  de un cierre sin dividendos (ADR 0006), siempre el mismo tipo en los dos extremos de la ventana:

  1. ``adj_close`` (``target_price_kind = "adj_close"``);
  2. ``close_split_adjusted`` de Yahoo (filas ``split_only``), ``target_close_only = True``;
  3. ``close_raw`` de Bolsamanía (``close_only``), ``target_close_only = True``.

  Con un salto del cierre sin confirmar dentro de la ventana, el target con cierre es nulo.
* ``y_med`` = mediana de ``y`` por fecha del universo elegible (``in_universe`` con target válido);
  ``y_cs = y - y_med`` (ADR 0029). Si la fecha tiene menos de ``min_names`` nombres con target,
  ``y_med`` e ``y_cs`` son nulos (``n_valid`` guarda el recuento).
* ``label_end_date`` y ``label_available`` vienen del calendario (``transform/panel.py``).
  ``exit_reason`` explica cada ``y`` nulo, con ``data/reference/exit_events.csv`` para las
  empresas que salieron de cotización.

El target en ``t`` solo usa precios entre ``t+1`` y ``label_end_date`` (más la existencia de precio
en ``t``); ``y_cs``, solo la misma fecha. Solo polars.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

KIND_ADJ = "adj_close"
KIND_SPLIT = "close_split_adjusted"
KIND_RAW = "close_raw"
REASON_OK = "ok"
REASONS = (
    REASON_OK,
    "not_in_universe",
    "not_matured",
    "no_price_t",
    "price_gap",
    "delisted_unresolved",
    "unconfirmed_event",
)
EXIT_EVENTS_FILE = "exit_events.csv"
REFERENCE_DIR = Path(__file__).resolve().parents[3] / "data" / "reference"

PRICE_COLUMNS = ("company_id", "date", "p_adj", "p_split", "p_raw")


def price_table(prices: pl.DataFrame) -> pl.DataFrame:
    """Tabla de precios del target a partir de ``prices_daily`` (interim) o de ``adj_close`` solo.

    Devuelve ``company_id, date, p_adj, p_split, p_raw``; un precio <= 0 o nulo queda nulo. Las
    filas ``split_only`` tienen ``adj_close`` nulo, así que caen al nivel 2 sin tratarse aparte.
    Falla si hay duplicados por ``(company_id, date)``.
    """
    cols = set(prices.columns)

    def pos(name: str) -> pl.Expr:
        if name not in cols:
            return pl.lit(None, dtype=pl.Float64)
        c = pl.col(name).cast(pl.Float64)
        return pl.when(c > 0).then(c).otherwise(None)

    out = prices.select(
        "company_id",
        "date",
        pos("adj_close").alias("p_adj"),
        pos("close_split_adjusted").alias("p_split"),
        pos("close_raw").alias("p_raw"),
    ).filter(
        pl.col("p_adj").is_not_null()
        | pl.col("p_split").is_not_null()
        | pl.col("p_raw").is_not_null()
    )
    if out.select(pl.struct("company_id", "date").is_duplicated().any()).item():
        raise ValueError("precios duplicados por (company_id, date)")
    return out


def load_exit_events(reference_dir: Path = REFERENCE_DIR) -> pl.DataFrame:
    """``company_id, exit_reason`` de ``exit_events.csv`` (vacío si no hay filas)."""
    schema = {"company_id": pl.String, "exit_reason": pl.String}
    path = reference_dir / EXIT_EVENTS_FILE
    if not path.exists():
        return pl.DataFrame(schema=schema)
    df = pl.read_csv(path, infer_schema=False)
    if df.height == 0:
        return pl.DataFrame(schema=schema)
    return df.select("company_id", "exit_reason").unique("company_id", keep="first")


def _unconfirmed_jump_windows(skel: pl.DataFrame, events: pl.DataFrame) -> pl.DataFrame:
    """Ventanas (empresa, entrada, salida) con un salto del cierre sin confirmar."""
    bad = events.filter(
        (pl.col("event_kind") == "close_jump")
        & (pl.col("classification") == "unclassified")
        & ~pl.col("confirmed")
    ).select("company_id", pl.col("date").alias("ev_date"))
    wins = (
        skel.filter(pl.col("entry_date").is_not_null())
        .select("company_id", "entry_date", "label_end_date")
        .unique()
    )
    hit = (
        wins.join(bad, on="company_id", how="inner")
        .filter(
            (pl.col("entry_date") < pl.col("ev_date"))
            & (pl.col("ev_date") <= pl.col("label_end_date"))
        )
        .select("company_id", "entry_date", "label_end_date")
        .unique()
        .with_columns(pl.lit(True).alias("has_unconfirmed"))
    )
    return hit


def compute_target(
    skeleton: pl.DataFrame,
    prices: pl.DataFrame,
    events: pl.DataFrame | None = None,
    exit_events: pl.DataFrame | None = None,
    min_names: int = 1,
) -> pl.DataFrame:
    """Añade al esqueleto el target y su procedencia.

    Columnas nuevas: ``y, y_med, y_cs, n_valid, target_price_kind, target_close_only, exit_reason``.

    ``prices`` es la salida de :func:`price_table`; ``events`` es ``price_adjustment_events``.
    """
    px = prices.select(
        "company_id",
        "date",
        *[pl.col(c).log().alias(f"l_{c}") for c in ("p_adj", "p_split", "p_raw")],
    )
    last = prices.group_by("company_id").agg(pl.col("date").max().alias("last_price_date"))

    def side(tag: str, key: str) -> pl.DataFrame:
        return px.rename(
            {"date": key, **{f"l_{c}": f"l_{c}_{tag}" for c in ("p_adj", "p_split", "p_raw")}}
        )

    s = (
        skeleton.join(
            px.select("company_id", "date", pl.lit(True).alias("has_price_t")),
            on=["company_id", "date"],
            how="left",
        )
        .join(side("e", "entry_date"), on=["company_id", "entry_date"], how="left")
        .join(side("x", "label_end_date"), on=["company_id", "label_end_date"], how="left")
        .join(last, on="company_id", how="left")
        .with_columns(pl.col("has_price_t").fill_null(False))
    )
    e_a, x_a = pl.col("l_p_adj_e"), pl.col("l_p_adj_x")
    e_s, x_s = pl.col("l_p_split_e"), pl.col("l_p_split_x")
    e_r, x_r = pl.col("l_p_raw_e"), pl.col("l_p_raw_x")
    kind = (
        pl.when(e_a.is_not_null() & x_a.is_not_null())
        .then(pl.lit(KIND_ADJ))
        .when(e_s.is_not_null() & x_s.is_not_null())
        .then(pl.lit(KIND_SPLIT))
        .when(e_r.is_not_null() & x_r.is_not_null())
        .then(pl.lit(KIND_RAW))
        .otherwise(None)
    )
    y_raw = (
        pl.when(kind == KIND_ADJ)
        .then(x_a - e_a)
        .when(kind == KIND_SPLIT)
        .then(x_s - e_s)
        .when(kind == KIND_RAW)
        .then(x_r - e_r)
        .otherwise(None)
    )
    s = s.with_columns(kind.alias("target_price_kind"), y_raw.alias("_y"))

    if events is not None and events.height:
        win = _unconfirmed_jump_windows(s, events)
        s = s.join(win, on=["company_id", "entry_date", "label_end_date"], how="left")
        flagged = pl.col("has_unconfirmed").fill_null(False) & (
            pl.col("target_price_kind") != KIND_ADJ
        )
    else:
        flagged = pl.lit(False)
    exits = exit_events if exit_events is not None else load_exit_events()
    s = s.join(
        exits.rename({"exit_reason": "_csv_reason"}), on="company_id", how="left"
    ).with_columns(flagged.alias("_unconfirmed"))

    gone = pl.col("last_price_date") < pl.col("label_end_date")
    reason = (
        pl.when(~pl.col("in_universe"))
        .then(pl.lit("not_in_universe"))
        .when(~pl.col("label_available"))
        .then(pl.lit("not_matured"))
        .when(~pl.col("has_price_t"))
        .then(pl.lit("no_price_t"))
        .when(pl.col("_y").is_null() & gone)
        .then(pl.coalesce("_csv_reason", pl.lit("delisted_unresolved")))
        .when(pl.col("_y").is_null())
        .then(pl.lit("price_gap"))
        .when(pl.col("_unconfirmed"))
        .then(pl.lit("unconfirmed_event"))
        .otherwise(pl.lit(REASON_OK))
    )
    s = s.with_columns(reason.alias("exit_reason"))
    ok = pl.col("exit_reason") == REASON_OK
    s = s.with_columns(
        pl.when(ok).then(pl.col("_y")).alias("y"),
        pl.when(ok).then(pl.col("target_price_kind") != KIND_ADJ).alias("target_close_only"),
        pl.when(ok).then(pl.col("target_price_kind")).alias("target_price_kind"),
    )
    n_valid = pl.col("y").is_not_null().sum().over("date")
    med = pl.col("y").median().over("date")
    s = s.with_columns(
        n_valid.alias("n_valid"),
        pl.when(n_valid >= min_names).then(med).alias("y_med"),
    ).with_columns(
        pl.when(pl.col("y_med").is_not_null()).then(pl.col("y") - pl.col("y_med")).alias("y_cs")
    )
    keep = [
        *skeleton.columns,
        "y", "y_med", "y_cs", "n_valid", "target_price_kind", "target_close_only", "exit_reason",
    ]  # fmt: skip
    return s.select(keep).sort("date", "company_id")
