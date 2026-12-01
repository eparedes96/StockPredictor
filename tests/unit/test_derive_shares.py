"""``derive-shares``: acciones = capital ÷ nominal vigente (ADR 0065)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.cli import main
from stockpredictor.intake import derive_shares as dsh
from stockpredictor.quality import input_schemas as isc  # noqa: F401  (contrato importable)
from stockpredictor.testing.input_packages import D


def _capital() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": ["a", "a", "a", "b", "c"],
            "as_of_date": [
                D(2020, 6, 30),
                D(2020, 12, 31),
                D(2021, 12, 31),
                D(2020, 12, 31),
                D(2020, 12, 31),
            ],
            "available_at": [
                D(2020, 8, 1),
                D(2021, 2, 20),
                D(2022, 2, 20),
                D(2021, 3, 1),
                D(2021, 3, 1),
            ],
            "capital_value": [500.0, 500.0, 500.0, 90.0, -1.0],
        }
    )


def _nominal() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "company_id": ["a", "a"],
            "valid_from": [D(2000, 1, 1), D(2021, 1, 1)],
            "nominal_value": [1.0, 0.5],  # split 2:1 el 2021-01-01
        }
    )


def test_derives_with_nominal_in_force_at_as_of_date() -> None:
    ok, rej, summ = dsh.derive_shares(_capital(), _nominal())
    a = ok.filter(pl.col("company_id") == "a").sort("as_of_date")
    # base de splits de cada as_of_date: 500/1, 500/1 y 500/0,5
    assert a["shares"].to_list() == [500.0, 500.0, 1000.0]
    assert a["nominal_value"].to_list() == [1.0, 1.0, 0.5]
    assert set(ok["shares_source"]) == {"capital_over_nominal"}
    assert set(ok.columns) == set(dsh.OUTPUT_COLUMNS)
    reasons = dict(zip(rej["company_id"], rej["reason"], strict=True))
    assert reasons == {"b": dsh.REASON_NO_NOMINAL, "c": dsh.REASON_BAD_VALUE}
    assert summ["derived"] == 3 and summ["rejected"] == 2


def test_conflicting_capital_is_rejected() -> None:
    cap = pl.concat(
        [
            _capital().head(1),
            _capital()
            .head(1)
            .with_columns(
                pl.col("capital_value") + 10, pl.col("available_at") + dt.timedelta(days=3)
            ),
        ]
    )
    ok, rej, _ = dsh.derive_shares(cap, _nominal())
    assert ok.height == 0 and set(rej["reason"]) == {dsh.REASON_DUPLICATE}


def test_missing_columns_and_duplicate_nominal() -> None:
    with pytest.raises(ValueError, match="faltan columnas"):
        dsh.derive_shares(_capital().drop("capital_value"), _nominal())
    with pytest.raises(ValueError, match="repetidos"):
        dsh.derive_shares(_capital(), pl.concat([_nominal(), _nominal().head(1)]))


def test_cli_writes_contract_table_and_signals_rejections(tmp_path: Path) -> None:
    _capital().write_csv(tmp_path / "cap.csv")
    _nominal().write_csv(tmp_path / "nom.csv")
    out = tmp_path / "out"
    argv = ["derive-shares", "--capital", str(tmp_path / "cap.csv"),
            "--nominal", str(tmp_path / "nom.csv"), "--out", str(out)]  # fmt: skip
    assert main(argv) == 1  # hay rechazadas
    got = pl.read_csv(out / "shares_outstanding.csv")
    assert got.height == 3 and (out / "shares_rejected.csv").exists()
    _capital().head(3).write_csv(tmp_path / "cap.csv")
    assert main([*argv, "--format", "parquet"]) == 0
    assert (out / "shares_outstanding.parquet").exists()
