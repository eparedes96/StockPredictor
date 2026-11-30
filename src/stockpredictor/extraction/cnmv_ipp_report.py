"""Informe de una instantánea del IPP de la CNMV: tabla de documentos, mapa de taxonomías y
cobertura del IBEX (FS-1, ADR 0054). Sin red.

La cobertura es **medida**: un semestre cuenta para un miembro si hay un XBRL descargado con
hechos numéricos y una fecha de publicación leída de la página de detalle (``available_at`` real).
"""

from __future__ import annotations

import datetime as dt
import gzip
from pathlib import Path

import polars as pl
import yaml

from stockpredictor.extraction.cnmv_ipp import DOCUMENTS_NAME, ISSUERS_NAME, read_csv
from stockpredictor.extraction.cnmv_ipp_parse import (
    IppParseError,
    scan_xbrl,
    schema_family,
    taxonomy_family,
)
from stockpredictor.extraction.manifest import MANIFEST_NAME, read_rows

REPO_ROOT = Path(__file__).resolve().parents[3]
REFERENCE_DIR = REPO_ROOT / "data" / "reference"
PREREGISTERED = REPO_ROOT / "configs" / "preregistered.yaml"
XBRL_ERA_START = dt.date(2008, 1, 1)  # primer XBRL con detalle observado: 2008-S1 (Elecnor)


def _min_semesters() -> int:
    years = yaml.safe_load(PREREGISTERED.read_text(encoding="utf8"))[
        "plan_b_min_years_fundamentals"
    ]
    return int(years) * 2


def scan_documents(sdir: Path) -> pl.DataFrame:
    """Une ``documents.csv`` con el escaneo del XBRL (hechos, taxonomía, unidades)."""
    docs = read_csv(sdir / DOCUMENTS_NAME)
    latest: dict[str, dict[str, str]] = {}
    for d in docs:
        latest[d["nreg"]] = d
    manifest = {r["ticker"]: r for r in read_rows(sdir / MANIFEST_NAME)}
    issuers = {r["code"]: r for r in read_csv(sdir / ISSUERS_NAME)}
    rows = []
    for nreg, d in latest.items():
        scan_fields: dict[str, object] = {
            "taxonomy": "",
            "taxonomy_family": "",
            "n_facts": None,
            "n_numeric": None,
            "n_contexts": None,
            "xbrl_sha256": "",
            "scan_error": "",
        }
        mx = manifest.get(f"xbrl:{nreg}")
        if d["xbrl_status"] == "ok" and mx and mx["file"]:
            scan_fields["xbrl_sha256"] = mx["sha256"]
            try:
                s = scan_xbrl(gzip.decompress((sdir / mx["file"]).read_bytes()))
                scan_fields.update(
                    taxonomy=s.taxonomy,
                    taxonomy_family=schema_family(s.schema_refs) or taxonomy_family(s.taxonomy),
                    n_facts=s.n_facts,
                    n_numeric=s.n_numeric,
                    n_contexts=s.n_contexts,
                )
            except IppParseError as exc:
                scan_fields["scan_error"] = str(exc)
        iss = issuers.get(d["issuer_code"], {})
        rows.append(
            {
                **d,
                "issuer_name": iss.get("name", ""),
                "issuer_type": iss.get("issuer_type", ""),
                **scan_fields,
            }
        )
    if not rows:
        return pl.DataFrame()
    df = pl.DataFrame(rows, infer_schema_length=None)
    return df.with_columns(
        pl.col("period_start").str.to_date(strict=False),
        pl.col("period_end").str.to_date(strict=False),
        pl.col("published_at").str.to_date(strict=False),
        pl.col("semester").cast(pl.Int64, strict=False),
        pl.col("fiscal_year").cast(pl.Int64, strict=False),
        pl.col("n_facts").cast(pl.Int64, strict=False),
        pl.col("n_numeric").cast(pl.Int64, strict=False),
        pl.col("n_contexts").cast(pl.Int64, strict=False),
        (pl.col("xbrl_status") == "ok").alias("has_xbrl"),
    )


def issuer_map(reference_dir: Path = REFERENCE_DIR) -> pl.DataFrame:
    return pl.read_csv(reference_dir / "cnmv_issuers.csv")


def ibex_coverage(
    docs: pl.DataFrame, min_semesters: int, reference_dir: Path = REFERENCE_DIR
) -> pl.DataFrame:
    """Por miembro del IBEX con pertenencia desde 2008: semestres con cifras y fecha real."""
    mem = pl.read_csv(
        reference_dir / "index_membership" / "ibex35.csv",
        try_parse_dates=True,
        schema_overrides={"valid_to": pl.Date, "valid_from": pl.Date},
    ).filter(pl.col("index_id") == "ibex35")
    mem = mem.with_columns(pl.col("valid_to").fill_null(dt.date(2999, 1, 1)))
    mem = mem.filter(pl.col("valid_to") >= XBRL_ERA_START)
    imap = issuer_map(reference_dir)
    usable = docs.filter(
        pl.col("has_xbrl")
        & (pl.col("n_numeric") > 0)
        & pl.col("published_at").is_not_null()
        & (
            pl.col("published_at") >= pl.col("period_end")
        )  # publicar antes del cierre = dato erróneo
    )
    out = []
    today = dt.date.today()
    for cid in sorted(mem["company_id"].unique()):
        spans = mem.filter(pl.col("company_id") == cid).select("valid_from", "valid_to").rows()
        issuers = imap.filter(pl.col("company_id") == cid)["issuer_code"].to_list()

        def in_window(day: dt.date, spans=spans) -> bool:
            return any(a <= day <= b for a, b in spans)

        # Semestres de pertenencia en la era XBRL: fin de semestre dentro de alguna ventana.
        sems = [
            dt.date(y, m, d)
            for y in range(XBRL_ERA_START.year, today.year + 1)
            for m, d in ((6, 30), (12, 31))
            if dt.date(y, m, d) < today
        ]
        member_sems = [s for s in sems if in_window(s)]
        have = (
            usable.filter(pl.col("issuer_code").is_in(issuers))["period_end"].unique().to_list()
            if issuers
            else []
        )
        # Cuenta por ``period_end`` real dentro de la pertenencia (hay ejercicios no naturales,
        # p. ej. Inditex cierra el 31 de enero y el 31 de julio); se acota al nº de semestres.
        covered = sorted({d for d in have if d is not None and in_window(d)})
        n_covered = min(len(covered), len(member_sems))
        out.append(
            {
                "company_id": cid,
                "issuers_mapped": len(issuers),
                "member_semesters": len(member_sems),
                "covered_semesters": n_covered,
                "covered_years": n_covered / 2,
                "assessable": len(member_sems) >= min_semesters,
                "meets_min": n_covered >= min_semesters,
                "first_covered": min(covered) if covered else None,
                "last_covered": max(covered) if covered else None,
            }
        )
    return pl.DataFrame(out, schema_overrides={"first_covered": pl.Date, "last_covered": pl.Date})


def build_report(sdir: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    docs = scan_documents(sdir)
    if docs.is_empty():
        raise SystemExit("la instantánea no tiene documentos")
    docs.write_parquet(out_dir / "documents.parquet")
    issuers = read_csv(sdir / ISSUERS_NAME)
    min_sem = _min_semesters()

    lines = [f"# Informe FS-1: IPP de la CNMV, instantánea `{sdir.name}`", ""]
    lines += [
        f"- Emisores en la lista: {len(issuers)}; con algún periodo descargado: "
        f"{docs['issuer_code'].n_unique()}.",
        f"- Documentos (emisor × semestre): {docs.height}; "
        f"con XBRL: {int(docs['has_xbrl'].sum())}.",
        "",
    ]
    status = docs.group_by("detail_status", "xbrl_status").len().sort("len", descending=True)
    lines += ["## Estado de los documentos", "", _md(status), ""]
    labels = docs.select(pl.col("period_label").str.replace(r"\d{4}", "AAAA")).unique()
    lines += [
        "## V1: ¿hay periodos distintos del semestre?",
        "",
        "Etiquetas de periodo distintas en el desplegable del IPP (año sustituido por AAAA): "
        + ", ".join(f"`{x}`" for x in sorted(labels["period_label"].to_list())) + ".",
        "",
    ]  # fmt: skip
    by_year = (
        docs.group_by("fiscal_year")
        .agg(
            pl.len().alias("documents"),
            pl.col("has_xbrl").sum().alias("with_xbrl"),
            (pl.col("detail_status") == "no_detail").sum().alias("no_detail"),
        )
        .sort("fiscal_year")
    )
    lines += ["## Documentos por ejercicio", "", _md(by_year), ""]

    tax = (
        docs.filter(pl.col("has_xbrl"))
        .group_by("issuer_type", "taxonomy_family", "fiscal_year")
        .agg(
            pl.len().alias("documents"),
            pl.col("n_facts").median().alias("median_facts"),
            pl.col("n_numeric").median().alias("median_numeric"),
            (pl.col("n_numeric") == 0).sum().alias("without_numeric"),
        )
        .sort("issuer_type", "fiscal_year", "taxonomy_family")
    )
    tax.write_csv(out_dir / "taxonomy_map.csv")
    fam = (
        docs.filter(pl.col("has_xbrl"))
        .group_by("issuer_type", "taxonomy_family")
        .agg(
            pl.len().alias("documents"),
            pl.col("fiscal_year").min().alias("year_from"),
            pl.col("fiscal_year").max().alias("year_to"),
        )
        .sort("issuer_type", "year_from")
    )
    lines += ["## Mapa de taxonomías por tipo de emisor y época", "", _md(fam), "",
              "Detalle por ejercicio en `taxonomy_map.csv`.", ""]  # fmt: skip

    delay = docs.filter(pl.col("published_at").is_not_null() & pl.col("period_end").is_not_null())
    if not delay.is_empty():
        d = (delay["published_at"] - delay["period_end"]).dt.total_days()
        vals = sorted(int(x) for x in d.to_list())

        def pct(p: float) -> int:
            return vals[min(len(vals) - 1, int(p * len(vals)))]

        lines += [
            "## Retraso entre fin de periodo y publicación (días)",
            "",
            f"n={len(vals)}; mín {vals[0]}, p5 {pct(0.05)}, mediana {pct(0.5)}, "
            f"p95 {pct(0.95)}, máx {vals[-1]}. Negativos: {sum(v < 0 for v in vals)}.",
            "",
        ]

    dup = (
        docs.filter(pl.col("period_end").is_not_null())
        .group_by("issuer_code", "period_end")
        .agg(pl.len().alias("n_nreg"), pl.col("published_at").n_unique().alias("n_pub"))
        .filter(pl.col("n_nreg") > 1)
    )
    n_dup_dates = int((dup["n_pub"] > 1).sum()) if dup.height else 0
    lines += [
        "## V2: reexpresiones y versiones",
        "",
        f"Pares emisor × fin de periodo con más de un `nreg`: {dup.height} "
        f"(con fechas de publicación distintas: {n_dup_dates}). "
        "El desplegable del IPP lista una presentación por semestre; si hay más de una, cada "
        "`nreg` se conserva con su fecha. Sin duplicados no se puede afirmar que el IPP "
        "conserve la versión original tras una reexpresión.",
        "",
    ]

    if (REFERENCE_DIR / "cnmv_issuers.csv").exists():
        cov = ibex_coverage(docs, min_sem)
        cov.write_csv(out_dir / "ibex_coverage.csv")
        assess = cov.filter(pl.col("assessable"))
        bad = assess.filter(~pl.col("meets_min"))
        frac = bad.height / assess.height if assess.height else float("nan")
        unmapped = cov.filter(pl.col("issuers_mapped") == 0)["company_id"].to_list()
        lines += [
            "## Cobertura del IBEX histórico (con sesgo de supervivencia no resuelto)",
            "",
            f"Miembros con pertenencia desde {XBRL_ERA_START.year}: {cov.height}; evaluables "
            f"(≥ {min_sem} semestres de pertenencia): {assess.height}. "
            f"Umbral `plan_b_min_years_fundamentals` = {min_sem // 2} años = {min_sem} semestres "
            "con cifras y fecha real de publicación.",
            "",
            f"**No alcanzan el umbral: {bad.height} de {assess.height} ({frac:.0%}).** "
            "Regla de parada: > 1/3 (ADR 0051).",
            "",
            _md(cov.sort("covered_semesters")),
            "",
            "Sin emisor asignado: "
            + (", ".join(unmapped) or "ninguno")
            + ".",
            "",
        ]  # fmt: skip
    report = out_dir / "coverage_report.md"
    report.write_text("\n".join(lines), encoding="utf8")
    return report


def _md(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.iter_rows():
        out.append("| " + " | ".join("" if v is None else str(v) for v in row) + " |")
    return "\n".join(out)
