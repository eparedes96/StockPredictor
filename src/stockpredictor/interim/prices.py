"""Interim de precios: une Yahoo y Bolsamanía en una tabla tipada y validada (CV-1, ADR 0039).

Reglas (ADR 0033 y 0035):

* Unión por ``company_id``, nunca por ticker; el ticker no pasa al interim.
* Yahoo manda. Bolsamanía aporta solo empresas que no tienen ninguna serie de Yahoo: mezclar fechas
  de las dos fuentes dentro de una misma empresa crearía saltos falsos (``close_raw`` frente a
  ``close_split_adjusted``). Las filas de Bolsamanía de empresas con Yahoo se descartan.
* Una empresa toma todas sus filas de una sola instantánea de Yahoo (la última de la lista):
  ``adj_close`` se reescala entre descargas y no se mezcla.
* ``adj_close`` inválido (<= 0 o por encima del cierre) se anula y la fila pasa a ``split_only``.
* La barra del día de la descarga, si se bajó antes de las 18:00 de Madrid, se descarta (puede estar
  sin cerrar).
* Eventos: splits y dividendos declarados por Yahoo, escalones del cociente ``adj_close / close``
  y saltos del cierre, clasificados contra los eventos declarados y ``price_jump_review.csv``.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

from stockpredictor.extraction.manifest import MANIFEST_NAME, read_rows, sha256_file
from stockpredictor.quality import schemas as sc

CODE_VERSION = "cv1.1"
MADRID = ZoneInfo("Europe/Madrid")
REFERENCE_DIR = Path(__file__).resolve().parents[3] / "data" / "reference"
REVIEW_CSV = "price_jump_review.csv"
PRICES_FILE = "prices_daily.parquet"
EVENTS_FILE = "price_adjustment_events.parquet"
MANIFEST_FILE = "manifest.json"


class InterimError(RuntimeError):
    """Entrada ``raw`` inconsistente con su manifiesto."""


@dataclass(frozen=True)
class InterimParams:
    ratio_step_min: float = 0.002  # |Δ ln(adj/close)| mínimo para ser un escalón
    close_jump_min: float = 0.25  # |Δ ln close| mínimo para un salto candidato
    event_match_days: int = 3  # tolerancia entre fecha de evento declarado y escalón
    dividend_rel_tol: float = 0.25  # error relativo admitido del escalón esperado
    last_bar_cutoff_hour: int = 18  # descargas antes de esta hora (Madrid) traen barra abierta


@dataclass(frozen=True)
class SourceSpec:
    provider: str  # yahoo | bolsamania
    snapshot_id: str


def _snap_dir(raw_dir: Path, spec: SourceSpec) -> Path:
    return raw_dir / "prices" / spec.provider / spec.snapshot_id


def _load_verified(raw_dir: Path, spec: SourceSpec) -> tuple[dict[str, object], Path]:
    """Comprueba sha256 de la tabla y del manifiesto fuente contra ``tables_manifest.json``."""
    sdir = _snap_dir(raw_dir, spec)
    info = json.loads((sdir / "tables_manifest.json").read_text(encoding="utf8"))
    if sha256_file(sdir / MANIFEST_NAME) != info["source_manifest_sha256"]:
        raise InterimError(f"{sdir}: manifest.csv no coincide con tables_manifest.json")
    for key in ("prices", "events"):
        if key in info and sha256_file(sdir / info[key]["file"]) != info[key]["sha256"]:
            raise InterimError(f"{sdir}: sha256 de {info[key]['file']} distinto del manifiesto")
    return info, sdir


def _last_bar_open(manifest: Path, params: InterimParams) -> pl.DataFrame:
    """Por empresa: fecha local de descarga si fue antes del cierre (barra abierta)."""
    rows = []
    for r in read_rows(manifest):
        if r["status"] != "ok" or not r["downloaded_at"]:
            continue
        local = dt.datetime.fromisoformat(r["downloaded_at"]).astimezone(MADRID)
        if local.hour < params.last_bar_cutoff_hour:
            rows.append({"company_id": r["company_id"], "open_bar_from": local.date()})
    return pl.DataFrame(rows, schema={"company_id": pl.String, "open_bar_from": pl.Date})


def load_yahoo(
    raw_dir: Path, snapshots: list[str], params: InterimParams
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, object], list[dict[str, str]]]:
    """Precios y eventos de Yahoo (una instantánea por empresa) y estadísticas de limpieza."""
    prices_parts: list[pl.DataFrame] = []
    event_parts: list[pl.DataFrame] = []
    stats: dict[str, object] = {"open_bar_dropped": 0, "empty_rows_dropped": 0}
    inputs: list[dict[str, str]] = []
    owner: dict[str, str] = {}
    for snap in snapshots:
        spec = SourceSpec("yahoo", snap)
        info, sdir = _load_verified(raw_dir, spec)
        inputs.append(
            {
                "provider": "yahoo",
                "snapshot_id": snap,
                "prices_sha256": info["prices"]["sha256"],  # type: ignore[index]
                "source_manifest_sha256": str(info["source_manifest_sha256"]),
            }
        )
        p = pl.read_parquet(sdir / "prices.parquet")
        e = pl.read_parquet(sdir / "events.parquet")
        open_bar = _last_bar_open(sdir / MANIFEST_NAME, params)
        p = p.join(open_bar.group_by("company_id").min(), on="company_id", how="left")
        n0 = p.height
        p = p.filter(pl.col("open_bar_from").is_null() | (pl.col("date") < pl.col("open_bar_from")))
        stats["open_bar_dropped"] = int(stats["open_bar_dropped"]) + n0 - p.height  # type: ignore[call-overload]
        for cid in p["company_id"].unique().to_list():
            owner[cid] = snap  # la última instantánea de la lista manda
        prices_parts.append(p.drop("open_bar_from"))
        event_parts.append(e)
    prices = pl.concat(prices_parts)
    events = pl.concat(event_parts)
    owner_df = pl.DataFrame({"company_id": list(owner), "owner": list(owner.values())})
    prices = prices.join(owner_df, on="company_id").filter(pl.col("snapshot_id") == pl.col("owner"))
    events = events.join(owner_df, on="company_id").filter(pl.col("snapshot_id") == pl.col("owner"))
    n0 = prices.height
    prices = prices.filter(
        pl.col("close_split_adjusted").is_not_null() | pl.col("adj_close").is_not_null()
    ).filter(pl.col("close_split_adjusted").is_not_null())
    stats["empty_rows_dropped"] = n0 - prices.height
    return prices.drop("owner", "ticker", "ts"), events.drop("owner", "ticker", "ts"), stats, inputs


def load_bolsamania(raw_dir: Path, snapshot: str) -> tuple[pl.DataFrame, dict[str, str]]:
    spec = SourceSpec("bolsamania", snapshot)
    info, sdir = _load_verified(raw_dir, spec)
    inp = {
        "provider": "bolsamania",
        "snapshot_id": snapshot,
        "prices_sha256": info["prices"]["sha256"],  # type: ignore[index]
        "source_manifest_sha256": str(info["source_manifest_sha256"]),
    }
    return pl.read_parquet(sdir / "prices.parquet"), inp


def standardize_yahoo(prices: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """``prices_daily`` de Yahoo; anula ``adj_close`` inválido. Devuelve (tabla, n anulados)."""
    adj = pl.col("adj_close")
    invalid = adj.is_not_null() & (
        (adj <= 0) | (adj > pl.col("close_split_adjusted") * (1 + sc.ADJ_ABOVE_CLOSE_TOL))
    )
    n_invalid = int(prices.select(invalid.sum()).item())
    out = prices.with_columns(
        pl.when(invalid).then(None).otherwise(adj).alias("adj_close"),
    ).with_columns(
        pl.lit(None, dtype=pl.Float64).alias("close_raw"),
        pl.when(pl.col("adj_close").is_not_null())
        .then(pl.lit("adj_only"))
        .otherwise(pl.lit("split_only"))
        .alias("price_quality"),
        pl.lit("yahoo").alias("source"),
        pl.lit(False).alias("is_test_data"),
    )
    return out.select(list(sc.PRICES_DAILY_COLUMNS)), n_invalid


def standardize_bolsamania(prices: pl.DataFrame) -> pl.DataFrame:
    out = prices.with_columns(
        pl.lit(None, dtype=pl.Float64).alias("close_split_adjusted"),
        pl.lit(None, dtype=pl.Float64).alias("adj_close"),
        pl.lit(None, dtype=pl.Int64).alias("volume"),
        pl.lit("close_only").alias("price_quality"),
        pl.lit("bolsamania").alias("source"),
        pl.lit(False).alias("is_test_data"),
    )
    return out.select(list(sc.PRICES_DAILY_COLUMNS))


def merge_sources(yahoo: pl.DataFrame, bolsa: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, int]]:
    """Yahoo manda; Bolsamanía solo aporta empresas sin ninguna fila de Yahoo."""
    yahoo_ids = yahoo["company_id"].unique().to_list()
    kept = bolsa.filter(~pl.col("company_id").is_in(yahoo_ids))
    # Una empresa con dos slugs en Bolsamanía puede repetir fecha: se conserva la primera por orden
    # estable solo si los valores coinciden; si no, el contrato (unicidad) lo rechaza.
    kept = kept.unique(maintain_order=True)
    info = {
        "bolsamania_rows_dropped_company_in_yahoo": bolsa.height - kept.height,
        "bolsamania_companies_used": kept["company_id"].n_unique(),
    }
    out = pl.concat([yahoo, kept]).sort("company_id", "date")
    return out, info


def load_review(reference_dir: Path = REFERENCE_DIR) -> pl.DataFrame:
    """``price_jump_review.csv``: revisión manual de saltos (vacío mientras nadie la rellene)."""
    path = reference_dir / REVIEW_CSV
    schema = {
        "company_id": pl.String,
        "date": pl.Date,
        "event_classification": pl.String,
        "confirmed": pl.String,
    }
    if not path.exists():
        return pl.DataFrame(schema=schema | {"confirmed": pl.Boolean})
    with path.open(newline="", encoding="utf8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return pl.DataFrame(schema=schema | {"confirmed": pl.Boolean})
    return pl.DataFrame(
        {
            "company_id": [r["company_id"] for r in rows],
            "date": [dt.date.fromisoformat(r["date"]) for r in rows],
            "event_classification": [r["event_classification"] for r in rows],
            "confirmed": [r["confirmed"].strip().lower() == "true" for r in rows],
        }
    )


def derive_events(
    prices: pl.DataFrame,
    declared: pl.DataFrame,
    review: pl.DataFrame,
    params: InterimParams,
    declared_source: str = "yahoo_event",
) -> pl.DataFrame:
    """Tabla ``price_adjustment_events``.

    * Declarados (Yahoo): splits (``declared``) y dividendos (``dividend``).
    * ``adj_ratio_step``: escalón de ``ln(adj_close / close_split_adjusted)`` entre sesiones con
      ``adj_close`` consecutivas. Se explica con un dividendo declarado cercano de importe
      compatible (``dividend``), con un split cercano (``declared``) o queda ``undeclared``.
    * ``close_jump``: salto del cierre (``close_raw`` si no hay ``close_split_adjusted``) mayor que
      ``close_jump_min``; sin evento declarado que lo explique queda ``unclassified``.
    La revisión manual (``confirmed``) sustituye la clasificación.
    """
    snap = prices.group_by("company_id").agg(pl.col("snapshot_id").last()).sort("company_id")
    snap_map = dict(zip(snap["company_id"], snap["snapshot_id"], strict=True))

    dec = declared.with_columns(
        pl.when(pl.col("event_type") == "split")
        .then(pl.lit("split"))
        .otherwise(pl.lit("dividend"))
        .alias("event_kind"),
        pl.lit(declared_source).alias("event_source"),
        pl.when(pl.col("event_type") == "split")
        .then(pl.lit("declared"))
        .otherwise(pl.lit("dividend"))
        .alias("classification"),
        pl.lit(None, dtype=pl.Float64).alias("ln_step"),
        pl.col("amount"),
        pl.col("split_ratio"),
        pl.lit(False).alias("confirmed"),
    ).select("company_id", "date", "event_kind", "event_source", "classification", "ln_step",
             "amount", "split_ratio", "confirmed", "snapshot_id")  # fmt: skip

    px = prices.with_columns(
        pl.coalesce("close_split_adjusted", "close_raw").alias("_close"),
    ).sort("company_id", "date")

    # Escalones del cociente: entre filas consecutivas con adj_close (no cruza huecos de adj).
    r = px.filter(pl.col("adj_close").is_not_null()).with_columns(
        (pl.col("adj_close") / pl.col("close_split_adjusted")).log().alias("_lr"),
    )
    r = r.with_columns(
        (pl.col("_lr") - pl.col("_lr").shift(1).over("company_id")).alias("ln_step"),
        pl.col("_close").shift(1).over("company_id").alias("_prev_close"),
    )
    steps = r.filter(pl.col("ln_step").abs() > params.ratio_step_min).select(
        "company_id", "date", "ln_step", "_prev_close", "snapshot_id"
    )

    divs = dec.filter(pl.col("event_kind") == "dividend").select(
        "company_id", pl.col("date").alias("ev_date"), pl.col("amount")
    )
    splits = dec.filter(pl.col("event_kind") == "split").select(
        "company_id", pl.col("date").alias("sp_date")
    )
    tol = dt.timedelta(days=params.event_match_days)
    cand = steps.join(divs, on="company_id", how="left").with_columns(
        pl.when(pl.col("amount").is_not_null() & (pl.col("_prev_close") > 0))
        .then(-(1 - pl.col("amount") / pl.col("_prev_close")).log())
        .otherwise(None)
        .alias("_expected")
    )
    ok = (
        ((pl.col("ev_date") - pl.col("date")).abs() <= tol)
        & pl.col("_expected").is_not_null()
        & (
            (pl.col("ln_step") - pl.col("_expected")).abs()
            <= pl.max_horizontal(
                pl.lit(params.ratio_step_min), pl.col("_expected").abs() * params.dividend_rel_tol
            )
        )
    )
    div_match = (
        cand.filter(ok)
        .select("company_id", "date")
        .unique()
        .with_columns(pl.lit(True).alias("_div_ok"))
    )
    sp_match = (
        steps.join(splits, on="company_id", how="inner")
        .filter((pl.col("sp_date") - pl.col("date")).abs() <= tol)
        .select("company_id", "date")
        .unique()
        .with_columns(pl.lit(True).alias("_sp_ok"))
    )
    step_ev = (
        steps.join(div_match, on=["company_id", "date"], how="left")
        .join(sp_match, on=["company_id", "date"], how="left")
        .with_columns(
            pl.when(pl.col("_div_ok").fill_null(False))
            .then(pl.lit("dividend"))
            .when(pl.col("_sp_ok").fill_null(False))
            .then(pl.lit("declared"))
            .otherwise(pl.lit("undeclared"))
            .alias("classification"),
            pl.lit("adj_ratio_step").alias("event_kind"),
            pl.lit("derived_ratio").alias("event_source"),
            pl.lit(None, dtype=pl.Float64).alias("amount"),
            pl.lit(None, dtype=pl.String).alias("split_ratio"),
            pl.lit(False).alias("confirmed"),
        )
        .select(dec.columns)
    )

    # Saltos del cierre.
    j = px.with_columns(
        (pl.col("_close").log() - pl.col("_close").log().shift(1).over("company_id")).alias(
            "ln_step"
        )
    )
    jumps = j.filter(pl.col("ln_step").abs() > params.close_jump_min)
    jump_ev = (
        jumps.join(splits, on="company_id", how="left")  # un split cercano explica el salto
        .with_columns(((pl.col("sp_date") - pl.col("date")).abs() <= tol).alias("_near"))
        .group_by("company_id", "date", "ln_step", "snapshot_id")
        .agg(pl.col("_near").any().alias("_near"))
        .with_columns(
            pl.when(pl.col("_near").fill_null(False))
            .then(pl.lit("declared"))
            .otherwise(pl.lit("unclassified"))
            .alias("classification"),
            pl.lit("close_jump").alias("event_kind"),
            pl.lit("derived_close").alias("event_source"),
            pl.lit(None, dtype=pl.Float64).alias("amount"),
            pl.lit(None, dtype=pl.String).alias("split_ratio"),
            pl.lit(False).alias("confirmed"),
        )
        .select(dec.columns)
    )

    out = pl.concat([dec, step_ev, jump_ev])
    if review.height:
        rv = review.rename({"event_classification": "_rv_class", "confirmed": "_rv_conf"})
        out = (
            out.join(rv, on=["company_id", "date"], how="left")
            .with_columns(
                pl.when(pl.col("_rv_conf").fill_null(False))
                .then(pl.col("_rv_class"))
                .otherwise(pl.col("classification"))
                .alias("classification"),
                pl.col("_rv_conf").fill_null(False).alias("confirmed"),
            )
            .drop("_rv_class", "_rv_conf")
        )
    del snap_map
    return out.sort("company_id", "date", "event_kind", "event_source").select(
        list(sc.EVENT_COLUMNS)
    )


def quality_summary(
    prices: pl.DataFrame, events: pl.DataFrame, stats: dict[str, object]
) -> dict[str, object]:
    """Cifras del informe de calidad (criterios de salida de CV-1)."""
    unexplained = events.filter(
        pl.col("event_kind").is_in(["adj_ratio_step", "close_jump"])
        & pl.col("classification").is_in(["undeclared", "unclassified"])
        & ~pl.col("confirmed")
    )
    # Huecos: más de 7 días naturales entre sesiones consecutivas de la misma empresa.
    gaps = (
        prices.sort("company_id", "date")
        .with_columns((pl.col("date") - pl.col("date").shift(1).over("company_id")).alias("_d"))
        .filter(pl.col("_d") > dt.timedelta(days=7))
    )
    return {
        "rows": prices.height,
        "companies": prices["company_id"].n_unique(),
        "rows_by_price_quality": dict(
            prices.group_by("price_quality").len().sort("price_quality").iter_rows()
        ),
        "rows_by_source": dict(prices.group_by("source").len().sort("source").iter_rows()),
        "companies_by_price_quality": {
            k: int(v)
            for k, v in prices.group_by("price_quality")
            .agg(pl.col("company_id").n_unique())
            .sort("price_quality")
            .iter_rows()
        },
        "unexplained_jumps": unexplained.height,
        "unexplained_jumps_by_kind": dict(
            unexplained.group_by("event_kind").len().sort("event_kind").iter_rows()
        ),
        "companies_with_gaps_gt7d": gaps["company_id"].n_unique(),
        "gaps_gt7d": gaps.height,
        "events_by_kind_class": [
            {"kind": k, "classification": c, "n": n}
            for k, c, n in events.group_by("event_kind", "classification")
            .len()
            .sort("event_kind", "classification")
            .iter_rows()
        ],
        **stats,
    }


def render_report(summary: dict[str, object], warnings: pl.DataFrame, interim_hash: str) -> str:
    lines = [
        f"# Interim de precios `{interim_hash}` (CV-1)",
        "",
        "**Todo resultado con estos datos: con sesgo de supervivencia (sin deslistadas).**",
        "",
        f"- Filas: {summary['rows']:,}; empresas: {summary['companies']}.",
        f"- Filas por calidad: {summary['rows_by_price_quality']}.",
        "- Empresas por calidad (una empresa puede tener varias): "
        f"{summary['companies_by_price_quality']}.",
        f"- Filas por fuente: {summary['rows_by_source']}.",
        "- `adj_close` inválido anulado (<= 0 o sobre el cierre): "
        f"{summary['adj_close_invalidated']}.",
        f"- Barras posiblemente sin cerrar descartadas: {summary['open_bar_dropped']}.",
        f"- Filas vacías de Yahoo descartadas: {summary['empty_rows_dropped']}.",
        f"- Filas de Bolsamanía descartadas por tener la empresa en Yahoo: "
        f"{summary['bolsamania_rows_dropped_company_in_yahoo']}.",
        f"- Saltos sin explicar: {summary['unexplained_jumps']} "
        f"({summary['unexplained_jumps_by_kind']}).",
        f"- Empresas con huecos > 7 días: {summary['companies_with_gaps_gt7d']} "
        f"({summary['gaps_gt7d']} huecos).",
        "",
        "## Eventos por tipo y clasificación",
        "",
        "| tipo | clasificación | n |",
        "|---|---|---|",
    ]
    for r in summary["events_by_kind_class"]:  # type: ignore[attr-defined]
        lines.append(f"| {r['kind']} | {r['classification']} | {r['n']} |")
    lines += ["", "## Avisos de contrato (no bloquean)", ""]
    if warnings.height:
        lines += ["| check | columna | casos |", "|---|---|---|"]
        lines += [f"| {c} | {col} | {n} |" for c, col, n in warnings.iter_rows()]
    else:
        lines.append("Ninguno.")
    return "\n".join(lines) + "\n"


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def interim_hash(inputs: list[dict[str, str]], params: InterimParams) -> str:
    """Hash direccionado por entradas: mismas instantáneas, parámetros y contrato → mismo hash."""
    blob = json.dumps(
        {
            "code_version": CODE_VERSION,
            "schema_version": sc.SCHEMA_VERSION,
            "params": asdict(params),
            "inputs": sorted(inputs, key=lambda d: (d["provider"], d["snapshot_id"])),
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def build_interim_prices(
    raw_dir: Path,
    out_dir: Path,
    yahoo_snapshots: list[str],
    bolsamania_snapshot: str | None,
    params: InterimParams | None = None,
    reference_dir: Path = REFERENCE_DIR,
    as_of: dt.date | None = None,
) -> Path:
    """Construye ``<out_dir>/<hash>/`` y devuelve su ruta (escritura atómica)."""
    params = params or InterimParams()
    as_of = as_of or dt.datetime.now(dt.UTC).date()
    y_prices, y_events, stats, inputs = load_yahoo(raw_dir, yahoo_snapshots, params)
    b_prices = pl.DataFrame(schema=sc.PRICES_DAILY_COLUMNS)
    if bolsamania_snapshot:
        raw_b, inp = load_bolsamania(raw_dir, bolsamania_snapshot)
        inputs.append(inp)
        b_prices = standardize_bolsamania(raw_b.drop("slug", "price_quality", "source"))
    y_std, n_invalid = standardize_yahoo(y_prices)
    stats["adj_close_invalidated"] = n_invalid
    prices, merge_info = merge_sources(y_std, b_prices)
    stats.update(merge_info)
    review = load_review(reference_dir)
    events = derive_events(prices, y_events, review, params)
    res = sc.validate_prices_daily(prices, as_of)
    sc.validate_price_adjustment_events(events, as_of)
    summary = quality_summary(prices, events, stats)
    h = interim_hash(inputs, params)
    final = out_dir / h
    tmp = out_dir / f".{h}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    prices.write_parquet(tmp / PRICES_FILE)
    events.write_parquet(tmp / EVENTS_FILE)
    (tmp / "quality_report.md").write_text(render_report(summary, res.warnings, h), encoding="utf8")
    manifest = {
        "interim_hash": h,
        "code_version": CODE_VERSION,
        "schema_version": sc.SCHEMA_VERSION,
        "params": asdict(params),
        "inputs": inputs,
        "reference": {
            REVIEW_CSV: sha256_file(reference_dir / REVIEW_CSV)
            if (reference_dir / REVIEW_CSV).exists()
            else None
        },
        "outputs": {
            PRICES_FILE: {"rows": prices.height, "sha256": sha256_file(tmp / PRICES_FILE)},
            EVENTS_FILE: {"rows": events.height, "sha256": sha256_file(tmp / EVENTS_FILE)},
        },
        "summary": summary,
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "derived": "regenerable desde raw; no es fuente de verdad",
    }
    (tmp / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, default=str), encoding="utf8")
    if final.exists():
        shutil.rmtree(final)
    tmp.rename(final)
    return final


def compare_snapshot_returns(a: pl.DataFrame, b: pl.DataFrame, tol: float = 1e-5) -> pl.DataFrame:
    """Regresión de retornos entre dos instantáneas de Yahoo (``company_id, date, adj_close``).

    Compara log-retornos de ``adj_close`` en las fechas comunes (no niveles: Yahoo reescala todo
    el histórico al añadir un dividendo). Devuelve por empresa el máximo |diferencia| y cuántos
    retornos superan ``tol``. Excluye la última fecha de ``a`` (barra posiblemente sin cerrar).
    """

    def rets(df: pl.DataFrame) -> pl.DataFrame:
        return (
            df.filter(pl.col("adj_close") > 0)
            .sort("company_id", "date")
            .with_columns(
                (
                    pl.col("adj_close").log()
                    - pl.col("adj_close").log().shift(1).over("company_id")
                ).alias("r"),
                pl.col("date").shift(1).over("company_id").alias("prev_date"),
            )
            .drop_nulls("r")
            .select("company_id", "date", "prev_date", "r")
        )

    last_a = a.group_by("company_id").agg(pl.col("date").max().alias("_last"))
    ra = rets(a).join(last_a, on="company_id").filter(pl.col("date") < pl.col("_last"))
    rb = rets(b)
    j = ra.join(rb, on=["company_id", "date", "prev_date"], suffix="_b")  # mismo par de sesiones
    return (
        j.with_columns((pl.col("r") - pl.col("r_b")).abs().alias("d"))
        .group_by("company_id")
        .agg(
            pl.len().alias("n_compared"),
            pl.col("d").max().alias("max_abs_diff"),
            (pl.col("d") > tol).sum().alias("n_changed"),
        )
        .sort("company_id")
    )
