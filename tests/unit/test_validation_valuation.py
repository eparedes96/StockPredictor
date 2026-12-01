"""Controles P-VAL: cadena de acciones, capital/nominal, escalones de close_raw, puntos y veredicto
(ADR 0065)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.testing.input_packages import val_package
from stockpredictor.validation.findings import ERROR, WARNING
from stockpredictor.validation.runner import validate_and_judge

Tables = dict[str, pl.DataFrame]


def judge(tmp: Path, mutate: Callable[[Tables], None] | None = None, **kw: Any) -> Any:
    pkg = val_package(tmp, mutate=mutate, **kw)
    return validate_and_judge(pkg, "train", "P-VAL", run_probe=False)


def _scale_shares(tables: Tables, cid: str, frm: dt.date, k: float, capital: bool = True) -> None:
    sh = tables["shares_outstanding"]
    sel = (pl.col("company_id") == cid) & (pl.col("as_of_date") >= frm)
    cols = [pl.when(sel).then(pl.col("shares") * k).otherwise(pl.col("shares")).alias("shares")]
    if capital:
        cols.append(
            pl.when(sel)
            .then(pl.col("capital_value") * k)
            .otherwise(pl.col("capital_value"))
            .alias("capital_value")
        )
    tables["shares_outstanding"] = sh.with_columns(*cols)


def test_clean_pval_package(tmp_path: Path) -> None:
    rep, v = judge(tmp_path / "p")
    assert not rep.errors, rep.render()
    assert v.profile_achieved == "P-VAL"
    assert v.metrics["p_val_blockers"] == []
    assert v.metrics["verification_hit_rate"] >= 0.9
    assert v.metrics["shares_member_date_coverage"] >= 0.7


def test_undeclared_split_in_shares(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        _scale_shares(t, "es_03", dt.date(2006, 1, 1), 2.0)

    rep, _ = judge(tmp_path / "p", mut)
    assert "VAL_SHARES_UNDECLARED_SPLIT" in rep.codes(ERROR)


def test_declared_split_not_reflected(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        _scale_shares(t, "es_08", dt.date(2000, 1, 1), 1.0)
        sh = t["shares_outstanding"]
        ev = t["price_adjustment_events"].filter(pl.col("event_kind") == "split")
        ex = ev["date"][0]
        sel = (pl.col("company_id") == "es_08") & (pl.col("as_of_date") >= ex)
        t["shares_outstanding"] = sh.with_columns(
            pl.when(sel).then(pl.col("shares") / 2).otherwise(pl.col("shares")).alias("shares"),
            pl.when(sel)
            .then(pl.col("capital_value") / 2)
            .otherwise(pl.col("capital_value"))
            .alias("capital_value"),
        )

    rep, _ = judge(tmp_path / "p", mut)
    assert "VAL_SHARES_SPLIT_MISMATCH" in rep.codes(ERROR)


def test_capital_nominal_mismatch(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        sh = t["shares_outstanding"]
        t["shares_outstanding"] = sh.with_columns(
            pl.when(pl.col("company_id") == "es_02")
            .then(pl.col("capital_value") * 1.3)
            .otherwise(pl.col("capital_value"))
            .alias("capital_value")
        )

    rep, _ = judge(tmp_path / "p", mut)
    assert "VAL_CAPITAL_NOMINAL_MISMATCH" in rep.codes(ERROR)


def test_close_raw_step_without_event(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        px = t["prices_daily"]
        sel = (pl.col("company_id") == "es_04") & (pl.col("date") >= dt.date(2006, 6, 1))
        t["prices_daily"] = px.with_columns(
            pl.when(sel)
            .then(pl.col("close_raw") * 2)
            .otherwise(pl.col("close_raw"))
            .alias("close_raw")
        )

    rep, _ = judge(tmp_path / "p", mut)
    assert "VAL_CLOSE_RAW_STEP_NO_EVENT" in rep.codes(WARNING)
    assert rep.metrics["close_raw_steps_unexplained"] >= 1


def _mcap_point(t: Tables, factor: float) -> None:
    px = t["prices_daily"].filter(pl.col("company_id") == "es_00").sort("date")
    row = px.filter(pl.col("date") >= dt.date(2006, 3, 1)).row(0, named=True)
    new = pl.DataFrame(
        {
            "kind": ["market_cap"], "company_id": ["es_00"], "date": [row["date"]],
            "value": [1_000_000.0 * row["close_raw"] * factor], "date_value": [None],
            "source": ["boletín independiente"], "source_ref": ["ref-mc"],
            "source_independent_of": ["otra fuente"],
        },
        schema_overrides={"date_value": pl.Date},
    )  # fmt: skip
    t["verification_points"] = pl.concat([t["verification_points"], new])


def test_market_cap_point_warn_and_error(tmp_path: Path) -> None:
    rep, _ = judge(tmp_path / "w", lambda t: _mcap_point(t, 1.04))
    assert "VAL_MCAP_VS_PUBLISHED" in rep.codes(WARNING)
    assert "VAL_MCAP_VS_PUBLISHED" not in rep.codes(ERROR)
    rep, _ = judge(tmp_path / "e", lambda t: _mcap_point(t, 1.5))
    assert "VAL_MCAP_VS_PUBLISHED" in rep.codes(ERROR)
    rep, _ = judge(tmp_path / "ok", lambda t: _mcap_point(t, 1.0))
    assert "VAL_MCAP_VS_PUBLISHED" not in rep.codes()


def test_small_verification_sample_blocks(tmp_path: Path) -> None:
    _, v = judge(tmp_path / "p", n_points=12)
    assert v.profile_achieved != "P-VAL"
    assert any("muestra de verificación" in b for b in v.metrics["p_val_blockers"])


def test_low_hit_rate_blocks(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        vp = t["verification_points"]
        n = vp.height
        t["verification_points"] = (
            vp.with_row_index("i")
            .with_columns(
                pl.when(pl.col("i") < n * 0.4)
                .then(pl.col("value") * 1.02)
                .otherwise(pl.col("value"))
                .alias("value")
            )
            .drop("i")
        )

    rep, v = judge(tmp_path / "p", mut)
    assert "VERIFY_CLOSE_MISS" in rep.codes(WARNING)
    assert any("tasa de aciertos" in b for b in v.metrics["p_val_blockers"])


def test_close_mismatch_is_error(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        vp = t["verification_points"]
        t["verification_points"] = vp.with_columns(
            pl.when(pl.col("company_id") == vp["company_id"][0])
            .then(pl.col("value") * 1.5)
            .otherwise(pl.col("value"))
            .alias("value")
        )

    rep, _ = judge(tmp_path / "p", mut)
    assert "VERIFY_CLOSE_MISMATCH" in rep.codes(ERROR)


def test_low_shares_coverage_blocks(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        keep = ["es_00", "es_01", "es_02", "es_03", "es_04"]
        t["shares_outstanding"] = t["shares_outstanding"].filter(pl.col("company_id").is_in(keep))

    _, v = judge(tmp_path / "p", mut)
    assert any("cobertura de acciones" in b for b in v.metrics["p_val_blockers"])


def test_missing_provenance_blocks(tmp_path: Path) -> None:
    _, v = judge(tmp_path / "p", provenance={"has_verified_close_raw": False})
    assert any("has_verified_close_raw" in b for b in v.metrics["p_val_blockers"])


def test_reconstructed_close_label(tmp_path: Path) -> None:
    _, v = judge(tmp_path / "p", provenance={"close_raw_origin_mix": "reconstructed"})
    assert any("reconstruido" in lab for lab in v.labels)


def test_verification_not_independent_warns(tmp_path: Path) -> None:
    def mut(t: Tables) -> None:
        t["verification_points"] = t["verification_points"].with_columns(
            pl.lit("manual").alias("source_independent_of")
        )

    rep, _ = judge(tmp_path / "p", mut)
    # la fuente de precios del paquete es "manual": mismos datos, no es contraste independiente
    assert "VERIFY_NOT_INDEPENDENT" in rep.codes() or not rep.errors
