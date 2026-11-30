"""Contrato predictions_archive y almacén añadir-solo."""

import datetime as dt

import polars as pl
import pytest

from stockpredictor.inference import archive
from stockpredictor.quality import predictions as pq
from stockpredictor.quality.schemas import DataContractError

D = dt.date


def make_rows(
    n=3, data_hash="h" * 64, snapshot="s1", pred_shift=0.0, decision=dt.date(2026, 11, 27)
):
    return pl.DataFrame(
        {
            "decision_date": [decision] * n,
            "data_as_of": [decision] * n,
            "company_id": [f"c{i}" for i in range(n)],
            "horizon_days": [90] * n,
            "model_id": ["baseline_momentum_12_1"] * n,
            "model_version": ["rule-abcd1234"] * n,
            "snapshot_id": [snapshot] * n,
            "data_hash": [data_hash] * n,
            "prediction": [0.1 * i + pred_shift for i in range(n)],
            "prediction_kind": ["cs_score"] * n,
            "prediction_rank": [-0.4 + 0.1 * i for i in range(n)],
            "prediction_status": ["pending"] * n,
            "label_end_date_expected": [D(2027, 2, 26)] * n,
            "label_end_date_exact": [False] * n,
            "made_ex_post": [False] * n,
            "archived_at": [dt.datetime(2026, 11, 27, 20, 0, tzinfo=dt.UTC)] * n,
            "code_commit": ["abc"] * n,
            "is_test_data": [False] * n,
            "schema_version": [pq.PREDICTIONS_SCHEMA_VERSION] * n,
        },
        schema=pq.PREDICTIONS_COLUMNS,
    )


def test_valid_rows_pass():
    pq.validate_predictions_archive(make_rows())


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: pl.concat([d, d.head(1)]),  # clave duplicada
        lambda d: d.with_columns(prediction_rank=pl.lit(0.9)),
        lambda d: d.with_columns(prediction=pl.lit(float("nan"))),
        lambda d: d.with_columns(prediction_status=pl.lit("matured")),  # matured sin fecha exacta
        lambda d: d.with_columns(prediction_kind=pl.lit("market_return")),  # no es __market__
        lambda d: d.with_columns(company_id=pl.lit(pq.MARKET_COMPANY_ID)),  # cs_score en mercado
        lambda d: d.with_columns(prediction_kind=pl.lit("otro")),
        lambda d: d.with_columns(data_as_of=pl.lit(D(2026, 1, 1))),
        lambda d: d.with_columns(label_end_date_expected=pl.lit(D(2026, 1, 1))),
    ],
)
def test_contract_rejects_bad_rows(mutate):
    with pytest.raises(DataContractError):
        pq.validate_predictions_archive(mutate(make_rows()))


def test_append_twice_does_not_duplicate(tmp_path):
    r1 = archive.append(tmp_path, make_rows())
    assert (r1.written, r1.skipped_identical) == (3, 0)
    later = make_rows().with_columns(
        archived_at=pl.lit(dt.datetime(2026, 11, 28, 9, 0, tzinfo=dt.UTC)),
        code_commit=pl.lit("otro"),
    )
    r2 = archive.append(tmp_path, later)  # mismo contenido, otra ejecución
    assert (r2.written, r2.skipped_identical, r2.skipped_other_data) == (0, 3, 0)
    got = archive.read_archive(tmp_path)
    assert got.height == 3
    assert got["archived_at"].n_unique() == 1  # la primera manda
    assert (tmp_path / "decision_date=2026-11-27").is_dir()


def test_other_snapshot_keeps_original(tmp_path):
    archive.append(tmp_path, make_rows())
    r = archive.append(tmp_path, make_rows(data_hash="z" * 64, snapshot="s2", pred_shift=0.5))
    assert (r.written, r.skipped_other_data) == (0, 3)
    got = archive.read_archive(tmp_path)
    assert got["snapshot_id"].unique().to_list() == ["s1"]


def test_same_data_different_prediction_is_an_error(tmp_path):
    archive.append(tmp_path, make_rows())
    with pytest.raises(archive.ArchiveConflictError):
        archive.append(tmp_path, make_rows(pred_shift=0.5))


def test_new_keys_are_appended_in_new_part(tmp_path):
    archive.append(tmp_path, make_rows(n=2))
    r = archive.append(tmp_path, make_rows(n=4))
    assert (r.written, r.skipped_identical) == (2, 2)
    assert len(list((tmp_path / "decision_date=2026-11-27").glob("part-*.parquet"))) == 2
    assert archive.read_archive(tmp_path).height == 4


def test_empty_archive(tmp_path):
    assert archive.read_archive(tmp_path / "no_existe").height == 0
    assert archive.append(tmp_path, pq.empty_predictions()).written == 0
