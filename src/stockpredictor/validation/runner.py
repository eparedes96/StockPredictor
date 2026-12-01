"""Orquesta los chequeos de validación sobre un paquete ingerido (ADR 0062)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from stockpredictor.quality.input_spec import load_thresholds
from stockpredictor.validation import (
    checks_l1,
    checks_l2,
    checks_l3,
    checks_l4,
    checks_val,
    package,
)
from stockpredictor.validation.findings import ERROR, Report
from stockpredictor.validation.verdict import Verdict, build_verdict


def validate_package(
    package_dir: Path, profile: str | None = None, run_probe: bool = True
) -> Report:
    """Ejecuta L0 a L4. Si L0 falla de forma que impide leer tablas, no sigue (no hay con qué)."""
    manifest, tables, as_of, _prof, l0 = package.load_package(package_dir, profile)
    report = Report(findings=list(l0))
    if manifest is None or as_of is None or not tables:
        return report
    if any(f.severity == ERROR and f.code in {"PKG_CONTRACT_VERSION"} for f in l0):
        return report
    report.extend(checks_l1.check_schema(tables, as_of))
    # L2 solo sobre tablas que cumplen el esquema: sobre columnas rotas daría ruido, no información.
    bad = {f.table for f in report.of(ERROR, "L1")}
    ok_tables = {n: d for n, d in tables.items() if n not in bad}
    report.extend(checks_l2.check_integrity(ok_tables, manifest))
    # L3 necesita las tablas mínimas y sin errores previos de esquema o integridad grave.
    needed = {"index_membership", "prices_daily"}
    blocking = {f.table for f in report.of(ERROR)}
    if needed <= set(ok_tables) and not (needed & blocking):
        th = load_thresholds()
        findings, metrics = checks_l3.check_coherence(ok_tables, manifest, th)
        report.extend(findings)
        report.metrics.update(metrics)
        findings, metrics = checks_l4.check_pit(ok_tables, manifest, th, run_probe)
        report.extend(findings)
        report.metrics.update(metrics)
        findings, metrics = checks_val.check_valuation(ok_tables, manifest, th)
        report.extend(findings)
        report.metrics.update(metrics)
    return report


def validate_and_judge(
    package_dir: Path,
    use: str = "train",
    profile: str | None = None,
    reference_date: dt.date | None = None,
    run_probe: bool = True,
) -> tuple[Report, Verdict]:
    """L0 a L5: informe de hallazgos y veredicto por perfil y uso."""
    manifest, tables, _as_of, prof, _l0 = package.load_package(package_dir, profile)
    report = validate_package(package_dir, profile, run_probe)
    th = load_thresholds()
    verdict = build_verdict(report, tables, manifest, use, prof, th, reference_date)
    return report, verdict
