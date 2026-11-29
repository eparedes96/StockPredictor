"""CV-1: contratos de precios e interim (datos sintéticos, sin red ni datos reales)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.extraction.manifest import MANIFEST_COLUMNS
from stockpredictor.interim import prices as ip
from stockpredictor.quality import schemas as sc

AS_OF = dt.date(2026, 11, 29)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dates(n: int, start: dt.date = dt.date(2020, 1, 6)) -> list[dt.date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def _write_snapshot(
    raw: Path,
    provider: str,
    snap: str,
    prices: pl.DataFrame,
    events: pl.DataFrame | None = None,
    downloaded_at: str = "2026-11-27T20:00:00+00:00",
) -> None:
    sdir = raw / "prices" / provider / snap
    sdir.mkdir(parents=True)
    prices.write_parquet(sdir / "prices.parquet")
    info: dict[str, object] = {
        "snapshot_id": snap,
        "prices": {"file": "prices.parquet", "sha256": _sha(sdir / "prices.parquet")},
    }
    if events is not None:
        events.write_parquet(sdir / "events.parquet")
        info["events"] = {"file": "events.parquet", "sha256": _sha(sdir / "events.parquet")}
    lines = [",".join(MANIFEST_COLUMNS)]
    key = "ticker" if provider == "yahoo" else "slug"
    for t, c in prices.select(key, "company_id").unique().iter_rows():
        row = dict.fromkeys(MANIFEST_COLUMNS, "")
        row.update(
            snapshot_id=snap, ticker=t, company_id=c, provider=provider, status="ok",
            downloaded_at=downloaded_at,
        )  # fmt: skip
        lines.append(",".join(row[k] for k in MANIFEST_COLUMNS))
    (sdir / "manifest.csv").write_text("\n".join(lines) + "\n", encoding="utf8")
    info["source_manifest_sha256"] = _sha(sdir / "manifest.csv")
    (sdir / "tables_manifest.json").write_text(json.dumps(info), encoding="utf8")


def _yahoo(company: str, ticker: str, closes: list[float], adj: list[float | None],
           snap: str = "y1", start: dt.date = dt.date(2020, 1, 6)) -> pl.DataFrame:  # fmt: skip
    n = len(closes)
    return pl.DataFrame(
        {
            "snapshot_id": [snap] * n,
            "company_id": [company] * n,
            "ticker": [ticker] * n,
            "date": _dates(n, start),
            "ts": [0] * n,
            "open": closes,
            "high": closes,
            "low": closes,
            "close_split_adjusted": closes,
            "adj_close": adj,
            "volume": [100] * n,
        },
        schema_overrides={"volume": pl.Int64, "ts": pl.Int64, "adj_close": pl.Float64},
    )


def _events(rows: list[dict[str, object]], snap: str = "y1") -> pl.DataFrame:
    schema = {
        "snapshot_id": pl.String, "company_id": pl.String, "ticker": pl.String,
        "date": pl.Date, "ts": pl.Int64, "event_type": pl.String, "amount": pl.Float64,
        "numerator": pl.Float64, "denominator": pl.Float64, "split_ratio": pl.String,
    }  # fmt: skip
    full = [
        {"snapshot_id": snap, "ts": 0, "numerator": None, "denominator": None,
         "split_ratio": None, "amount": None, **r}
        for r in rows
    ]  # fmt: skip
    return pl.DataFrame(full, schema=schema)


def _bolsa(company: str, slug: str, closes: list[float], start: dt.date) -> pl.DataFrame:
    n = len(closes)
    return pl.DataFrame(
        {
            "snapshot_id": ["b1"] * n, "company_id": [company] * n, "slug": [slug] * n,
            "date": _dates(n, start), "close_raw": closes, "high": closes, "low": closes,
            "open": closes, "price_quality": ["close_only"] * n, "source": ["bolsamania"] * n,
        }
    )  # fmt: skip


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    r = tmp_path / "raw"
    flat = [10.0 + 0.01 * i for i in range(40)]
    # es_a: dividendo declarado de 0,5 en la sesión 20 → escalón del cociente adj/close.
    adj_a = [c * (0.95 if i < 20 else 1.0) for i, c in enumerate(flat)]
    a = _yahoo("es_a", "AAA.MC", flat, adj_a)
    # es_b: escalón sin evento declarado.
    adj_b = [c * (0.9 if i < 10 else 1.0) for i, c in enumerate(flat)]
    b = _yahoo("es_b", "BBB.MC", flat, adj_b)
    # es_c: adj_close inválido (por encima del cierre) en 5 filas → split_only.
    adj_c = [c * (1.5 if i < 5 else 1.0) for i, c in enumerate(flat)]
    c = _yahoo("es_c", "CCC.MC", flat, adj_c)
    ev = _events(
        [
            {"company_id": "es_a", "ticker": "AAA.MC", "date": _dates(40)[20],
             "event_type": "dividend", "amount": 0.5},
            {"company_id": "es_a", "ticker": "AAA.MC", "date": _dates(40)[30],
             "event_type": "split", "numerator": 2.0, "denominator": 1.0, "split_ratio": "2:1"},
        ]
    )  # fmt: skip
    _write_snapshot(r, "yahoo", "y1", pl.concat([a, b, c]), ev)
    # Bolsamanía: es_a (ya en Yahoo, se descarta) y es_d (solo Bolsamanía, con un salto del 40 %).
    d_close = [5.0] * 10 + [3.0] * 10
    _write_snapshot(
        r,
        "bolsamania",
        "b1",
        pl.concat([_bolsa("es_a", "A-SLUG", [9.0] * 5, dt.date(2019, 1, 7)),
                   _bolsa("es_d", "D-SLUG", d_close, dt.date(2019, 1, 7))]),
    )  # fmt: skip
    return r


def _build(raw: Path, out: Path, **kw: object) -> Path:
    return ip.build_interim_prices(
        raw,
        out,
        ["y1"],
        "b1",
        reference_dir=raw / "ref",
        as_of=AS_OF,
        **kw,  # type: ignore[arg-type]
    )


def test_build_rules_and_events(raw: Path, tmp_path: Path) -> None:
    out = _build(raw, tmp_path / "interim")
    p = pl.read_parquet(out / ip.PRICES_FILE)
    ev = pl.read_parquet(out / ip.EVENTS_FILE)
    assert "ticker" not in p.columns and "slug" not in p.columns
    q = dict(p.group_by("company_id").agg(pl.col("price_quality").first()).iter_rows())
    assert q == {"es_a": "adj_only", "es_b": "adj_only", "es_c": "split_only", "es_d": "close_only"}
    # Bolsamanía no aporta filas de es_a (tiene Yahoo).
    assert p.filter(
        (pl.col("company_id") == "es_a") & (pl.col("source") == "bolsamania")
    ).is_empty()
    # es_c: las 5 filas con adj_close > cierre se anulan y pasan a split_only.
    c = p.filter(pl.col("company_id") == "es_c")
    assert c.filter(pl.col("price_quality") == "split_only").height == 5
    assert c["adj_close"].null_count() == 5
    steps = ev.filter(pl.col("event_kind") == "adj_ratio_step")
    cls = dict(zip(steps["company_id"], steps["classification"], strict=True))
    assert cls["es_a"] == "dividend" and cls["es_b"] == "undeclared"
    jumps = ev.filter(pl.col("event_kind") == "close_jump")
    assert jumps["company_id"].to_list() == ["es_d"]
    assert jumps["classification"].to_list() == ["unclassified"]
    assert ev.filter(pl.col("event_kind") == "split")["classification"].to_list() == ["declared"]
    s = json.loads((out / ip.MANIFEST_FILE).read_text(encoding="utf8"))["summary"]
    assert s["unexplained_jumps"] == 2  # es_b y es_d


def test_build_is_reproducible(raw: Path, tmp_path: Path) -> None:
    o1 = _build(raw, tmp_path / "i1")
    o2 = _build(raw, tmp_path / "i2")
    assert o1.name == o2.name
    for f in (ip.PRICES_FILE, ip.EVENTS_FILE):
        assert _sha(o1 / f) == _sha(o2 / f)


def test_hash_changes_with_inputs(raw: Path, tmp_path: Path) -> None:
    a = _build(raw, tmp_path / "i1")
    other = ip.build_interim_prices(
        raw, tmp_path / "i2", ["y1"], None, reference_dir=raw / "ref", as_of=AS_OF
    )
    assert a.name != other.name


def test_tampered_raw_is_rejected(raw: Path, tmp_path: Path) -> None:
    pq = raw / "prices" / "yahoo" / "y1" / "prices.parquet"
    pq.write_bytes(pq.read_bytes() + b"x")
    with pytest.raises(ip.InterimError):
        _build(raw, tmp_path / "i")


def test_same_ticker_different_company_not_merged(tmp_path: Path) -> None:
    r = tmp_path / "raw"
    flat = [10.0] * 5
    x = _yahoo("es_old", "GAM.MC", flat, flat)
    y = _yahoo("es_new", "GAM.MC", flat, flat, start=dt.date(2021, 1, 4))
    _write_snapshot(r, "yahoo", "y1", pl.concat([x, y]), _events([]))
    out = ip.build_interim_prices(r, tmp_path / "o", ["y1"], None, reference_dir=r, as_of=AS_OF)
    p = pl.read_parquet(out / ip.PRICES_FILE)
    assert p.group_by("company_id").len().sort("company_id")["len"].to_list() == [5, 5]


def test_last_snapshot_owns_company(tmp_path: Path) -> None:
    r = tmp_path / "raw"
    flat = [10.0] * 5
    _write_snapshot(r, "yahoo", "y1", _yahoo("es_a", "A.MC", flat, flat, "y1"), _events([]))
    new = _yahoo("es_a", "A.MC", flat, [c * 0.5 for c in flat], "y2")
    _write_snapshot(r, "yahoo", "y2", new, _events([], "y2"))
    out = ip.build_interim_prices(
        r, tmp_path / "o", ["y1", "y2"], None, reference_dir=r, as_of=AS_OF
    )
    p = pl.read_parquet(out / ip.PRICES_FILE)
    assert p["snapshot_id"].unique().to_list() == ["y2"] and p.height == 5


def test_open_bar_dropped(tmp_path: Path) -> None:
    r = tmp_path / "raw"
    flat = [10.0] * 5
    last = _dates(5)[-1]
    # Descarga el mismo día de la última barra a las 10:00 UTC (11:00 en Madrid): sin cerrar.
    at = f"{last.isoformat()}T10:00:00+00:00"
    _write_snapshot(r, "yahoo", "y1", _yahoo("es_a", "A.MC", flat, flat), _events([]), at)
    out = ip.build_interim_prices(r, tmp_path / "o", ["y1"], None, reference_dir=r, as_of=AS_OF)
    p = pl.read_parquet(out / ip.PRICES_FILE)
    assert p.height == 4 and p["date"].max() < last


def test_review_confirms_classification(raw: Path, tmp_path: Path) -> None:
    ref = raw / "ref"
    ref.mkdir()
    jump_date = _dates(20, dt.date(2019, 1, 7))[10]
    (ref / ip.REVIEW_CSV).write_text(
        "company_id,date,event_classification,confirmed\n"
        f"es_d,{jump_date.isoformat()},declared,true\n",
        encoding="utf8",
    )
    out = _build(raw, tmp_path / "i")
    ev = pl.read_parquet(out / ip.EVENTS_FILE).filter(pl.col("event_kind") == "close_jump")
    assert ev["classification"].to_list() == ["declared"] and ev["confirmed"].to_list() == [True]


def test_no_join_by_ticker_in_interim_code() -> None:
    src = Path(ip.__file__).read_text(encoding="utf8")
    assert 'on="ticker"' not in src and 'on=["ticker"' not in src


def test_returns_regression_ignores_rescaling() -> None:
    base = [10.0, 10.5, 10.2, 10.8, 11.0, 11.1]
    a = _yahoo("es_a", "A.MC", base, base).select("company_id", "date", "adj_close")
    # Yahoo reescala todo el histórico (+dividendo): niveles distintos, mismos retornos.
    b = a.with_columns(pl.col("adj_close") * 0.97)
    res = ip.compare_snapshot_returns(a, b)
    assert res["n_changed"].to_list() == [0]
    # Un retorno distinto sí se detecta.
    c = a.with_columns(
        pl.when(pl.col("date") >= a["date"][3]).then(pl.col("adj_close") * 1.02)
        .otherwise(pl.col("adj_close")).alias("adj_close")
    )  # fmt: skip
    assert ip.compare_snapshot_returns(a, c)["n_changed"].to_list() == [1]


# ---- contratos -------------------------------------------------------------------------------


def _row(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "company_id": "es_a", "date": dt.date(2020, 1, 6), "close_split_adjusted": 10.0,
        "close_raw": None, "adj_close": 9.5, "open": 10.0, "high": 10.0, "low": 10.0,
        "volume": 100, "price_quality": "adj_only", "source": "yahoo", "snapshot_id": "y1",
        "is_test_data": False,
    }  # fmt: skip
    return {**base, **kw}


def _prices(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=sc.PRICES_DAILY_COLUMNS)


def test_contract_accepts_valid_table() -> None:
    res = sc.validate_prices_daily(_prices([_row()]), AS_OF)
    assert res.n_rows == 1 and res.schema_version == sc.SCHEMA_VERSION


@pytest.mark.parametrize(
    ("rows", "label"),
    [
        ([_row(), _row()], "duplicados"),
        ([_row(date=dt.date(2030, 1, 1))], "fecha futura"),
        ([_row(close_split_adjusted=0.0, adj_close=None, price_quality="split_only")], "cierre 0"),
        ([_row(adj_close=-1.0)], "adj_close negativo"),
        ([_row(close_split_adjusted=None, adj_close=9.0)], "adj_close sin close"),
        ([_row(adj_close=11.0)], "adj_close sobre el cierre"),
        ([_row(price_quality="close_only")], "calidad incoherente"),
        ([_row(price_quality="otra")], "calidad desconocida"),
        ([_row(source="yahoo", close_raw=5.0)], "close_raw de Yahoo"),
        ([_row(company_id=None)], "sin company_id"),
        ([_row(volume=-1)], "volumen negativo"),
    ],
)
def test_contract_rejects_bad_prices(rows: list[dict[str, object]], label: str) -> None:
    with pytest.raises(sc.DataContractError):
        sc.validate_prices_daily(_prices(rows), AS_OF)


def test_contract_rejects_extra_or_wrong_columns() -> None:
    df = _prices([_row()]).with_columns(pl.lit("X.MC").alias("ticker"))
    with pytest.raises(sc.DataContractError):
        sc.validate_prices_daily(df, AS_OF)


def test_contract_warns_without_blocking() -> None:
    res = sc.validate_prices_daily(_prices([_row(high=9.0, low=10.0)]), AS_OF)
    assert "high_not_below_low" in res.warnings["check"].to_list()


def _ev(**kw: object) -> dict[str, object]:
    base: dict[str, object] = {
        "company_id": "es_a", "date": dt.date(2020, 1, 6), "event_kind": "adj_ratio_step",
        "event_source": "derived_ratio", "classification": "undeclared", "ln_step": 0.01,
        "amount": None, "split_ratio": None, "confirmed": False, "snapshot_id": "y1",
    }  # fmt: skip
    return {**base, **kw}


@pytest.mark.parametrize(
    "rows",
    [
        [_ev(), _ev()],
        [_ev(date=dt.date(2030, 1, 1))],
        [_ev(classification="raro")],
        [_ev(ln_step=None)],
        [_ev(event_kind="split", event_source="yahoo_event", classification="undeclared")],
        [_ev(event_kind="dividend", event_source="yahoo_event", classification="dividend")],
    ],
)
def test_contract_rejects_bad_events(rows: list[dict[str, object]]) -> None:
    with pytest.raises(sc.DataContractError):
        sc.validate_price_adjustment_events(pl.DataFrame(rows, schema=sc.EVENT_COLUMNS), AS_OF)


def test_contract_accepts_valid_events() -> None:
    sc.validate_price_adjustment_events(pl.DataFrame([_ev()], schema=sc.EVENT_COLUMNS), AS_OF)
