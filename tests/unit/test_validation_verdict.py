"""L5: veredicto por perfil y uso (ADR 0062)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.cli import main
from stockpredictor.quality.input_spec import load_thresholds
from stockpredictor.testing.input_packages import D, build, long_fundamentals, long_package
from stockpredictor.validation import verdict as vd
from stockpredictor.validation.runner import validate_and_judge

REF = dt.date(2026, 12, 1)


def judge(pkg: Path, use: str = "train", profile: str | None = None, ref: dt.date = REF):  # type: ignore[no-untyped-def]
    return validate_and_judge(pkg, use, profile, ref, run_probe=False)


def test_windows_formula_matches_ibex_orders_of_magnitude() -> None:
    th = load_thresholds()
    w90 = vd.disjoint_windows(D(2000, 1, 3), D(2026, 11, 27), 90, th)
    w365 = vd.disjoint_windows(D(2000, 1, 3), D(2026, 11, 27), 365, th)
    assert 55 <= w90 <= 70  # N_eff medido de P1-0: 62
    assert 11 <= w365 <= 16  # N_eff medido de P1-0: 13
    assert vd.window_label(w365, th) == "viable"
    assert vd.window_label(5, th) == "exploratorio" and vd.window_label(2, th) == "no_evaluable"


def test_long_clean_package_is_apto(tmp_path: Path) -> None:
    _, v = judge(long_package(tmp_path / "p", n_companies=40))
    assert v.status == vd.APTO, (v.blocking, v.labels)
    assert v.profile_achieved == "P-TECH"
    assert v.horizons["h90"]["label"] == "viable" and v.horizons["h365"]["label"] == "viable"


def test_exits_without_prices_force_survivorship_label(tmp_path: Path) -> None:
    _, v = judge(long_package(tmp_path / "p", n_companies=40, exits_have_prices=False))
    assert v.status == vd.CON_ETIQUETA, (v.status, v.blocking)
    assert any("supervivencia" in x for x in v.labels)


def test_short_history_is_not_evaluable(tmp_path: Path) -> None:
    _, v = judge(long_package(tmp_path / "p", years=6.0, n_exits=2))
    assert v.status == vd.NO_APTO
    assert any("evaluable" in b for b in v.blocking)


def test_exploratory_window_range(tmp_path: Path) -> None:
    # h90 queda viable y h365 exploratorio con ~16 años: 8 train + 3 reserva + 5 ventanas de 365
    _, v = judge(long_package(tmp_path / "p", n_companies=40, years=17.0, n_exits=2))
    assert v.horizons["h365"]["label"] == "exploratorio"
    assert v.status == vd.EXPLORATORIO, (v.status, v.blocking)


def test_narrow_universe_blocks_or_labels(tmp_path: Path) -> None:
    _, v = judge(long_package(tmp_path / "p", n_companies=6, n_exits=1))
    assert v.status == vd.NO_APTO
    assert any("elegibles" in b for b in v.blocking)
    _, v2 = judge(long_package(tmp_path / "q", n_companies=20, n_exits=2))
    assert any("universo estrecho" in x for x in v2.labels)
    assert v2.status == vd.CON_ETIQUETA


def test_test_data_package_cannot_train(tmp_path: Path) -> None:
    _, v = judge(long_package(tmp_path / "p", is_test_data=True))
    assert v.status == vd.NO_APTO and any("prueba" in b for b in v.blocking)


def test_errors_block(tmp_path: Path) -> None:
    from stockpredictor.testing.input_packages import prices

    pkg = build(
        tmp_path / "p", {"prices_daily": prices().with_columns(pl.lit(-1.0).alias("adj_close"))}
    )
    _, v = judge(pkg)
    assert v.status == vd.NO_APTO


def test_infer_verdict_age_and_history(tmp_path: Path) -> None:
    pkg = long_package(tmp_path / "p", n_companies=40)
    _, ok = judge(
        pkg,
        "infer",
        ref=dt.date.fromisoformat(json.loads((pkg / "manifest.json").read_text())["as_of"]),
    )
    assert ok.status in (vd.APTO, vd.CON_ETIQUETA), ok.blocking
    _, old = judge(pkg, "infer", ref=REF + dt.timedelta(days=400))
    assert old.status == vd.NO_APTO and any("caducado" in b for b in old.blocking)
    _, short = judge(long_package(tmp_path / "q", years=0.5, n_exits=0), "infer", ref=REF)
    assert short.status == vd.NO_APTO


def test_p_fund_requested_without_fundamentals_is_rejected(tmp_path: Path) -> None:
    _, v = judge(long_package(tmp_path / "p", n_companies=40), profile="P-FUND")
    assert v.status == vd.NO_APTO and v.blocking


def _fund_pkg(tmp: Path, **kw) -> Path:  # type: ignore[no-untyped-def]
    return long_package(
        tmp, n_companies=40, profile="P-FUND",
        extra={"fundamentals_reported": long_fundamentals(**kw)},
    )  # fmt: skip


def test_p_fund_reached_with_version_label(tmp_path: Path) -> None:
    _, v = judge(_fund_pkg(tmp_path / "p"), profile="P-FUND")
    assert v.status == vd.CON_ETIQUETA, (v.status, v.blocking, v.metrics.get("p_fund_blockers"))
    assert v.profile_achieved == "P-FUND"
    assert "sin versiones point-in-time" in v.labels
    assert v.metrics["years_fundamentals_real"] > 20


def test_p_fund_short_history_falls_back(tmp_path: Path) -> None:
    pkg = _fund_pkg(tmp_path / "p", years=2.5)
    _, v = judge(pkg, profile="P-FUND")
    assert v.status == vd.NO_APTO
    assert v.profile_achieved == "P-TECH"
    assert v.metrics["p_fund_blockers"]
    _, tech = judge(pkg, profile="P-TECH")
    assert tech.status in (vd.APTO, vd.CON_ETIQUETA)


def test_p_fund_estimated_dates_label_and_p_val_not_reached(tmp_path: Path) -> None:
    pkg = _fund_pkg(tmp_path / "p", estimated=True)
    _, v = judge(pkg, profile="P-FUND")
    # el manifiesto declara available_at_origin=source: la contradicción es un error
    assert v.status == vd.NO_APTO
    ok_pkg = long_package(
        tmp_path / "q", n_companies=40, profile="P-FUND",
        extra={"fundamentals_reported": long_fundamentals(estimated=True)},
        provenance={"membership_reconstructed": False, "available_at_origin": "estimated",
                    "has_verified_close_raw": False},
    )  # fmt: skip
    _, v2 = judge(ok_pkg, profile="P-FUND")
    # todas las fechas estimadas: P-FUND exige >= 80 % con fecha real
    assert v2.status == vd.NO_APTO and v2.profiles["P-VAL"] == vd.NO_APTO
    assert any("fecha real" in b for b in v2.metrics["p_fund_blockers"])


def test_verdict_json_is_deterministic_and_has_limits(tmp_path: Path) -> None:
    pkg = long_package(tmp_path / "p", n_companies=40)
    a = judge(pkg)[1].to_json()
    b = judge(pkg)[1].to_json()
    assert a == b
    d = json.loads(a)
    assert d["package_hash"] and d["thresholds_hash"] and d["not_checkable"]


def test_cli_writes_verdict_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pkg = long_package(tmp_path / "p", n_companies=40, exits_have_prices=False)
    out = tmp_path / "out"
    rc = main(
        [
            "validate-input",
            "--package",
            str(pkg),
            "--out",
            str(out),
            "--no-probe",
            "--reference-date",
            "2026-12-01",
        ]
    )
    assert rc == 1  # apto con etiqueta (sesgo de supervivencia)
    assert json.loads((out / "verdict.json").read_text())["status"] == "APTO_CON_ETIQUETA"
    assert "Etiquetas obligatorias" in capsys.readouterr().out
    bad = long_package(tmp_path / "q", years=3.0, n_exits=1)
    assert main(["validate-input", "--package", str(bad), "--no-probe"]) == 2
