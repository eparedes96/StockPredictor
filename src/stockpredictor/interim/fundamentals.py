# ruff: noqa: E501
"""Interim de fundamentales: del XBRL del IPP de la CNMV a una tabla larga y validada (FS-2, ADR 0055).

Reglas:

* Unión por ``company_id``: el emisor del IPP (``CIF #tipo``) se traduce con
  ``data/reference/cnmv_issuers.csv``; un emisor sin fila se cuenta y se deja fuera, no se adivina.
* ``available_at`` = fecha de publicación leída de la página de detalle (``cnmv_detail``). Si falta o es
  anterior al cierre (error de la fuente, ADR 0054) se estima con el retraso conservador del
  pre-registro (ADR 0051) y se marca ``available_at_estimated``. La hora de publicación no existe en la
  fuente: la regla "si se publica tras el cierre vale desde la sesión siguiente" es de ``transform/``.
* Versiones (regla 2): cada informe trae también las cifras comparativas del periodo anterior. Si una
  cifra comparativa difiere de la ya conocida, entra como una **versión posterior** con el
  ``available_at`` del informe que la trae (``is_restated``); la primera versión se conserva en
  ``first_release_value``. Lo que el IPP no permite saber (si un ``nreg`` ya era una reexpresión) se
  anota en ``docs/limitaciones.md``.
* Nulos: ``ok``, ``not_applicable`` (concepto sin sentido para la entidad, p. ej. ingresos de un banco),
  ``not_reported`` (el informe no trae el concepto) y ``extraction_error`` (conflicto de valores,
  unidad desconocida).
* Entrada verificada: sha256 de cada XBRL contra el manifiesto de la instantánea.
"""

from __future__ import annotations

import concurrent.futures as cf
import csv
import datetime as dt
import gzip
import hashlib
import json
import logging
import math
import os
import shutil
import subprocess
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import polars as pl
import yaml

from stockpredictor.extraction.cnmv_ipp_parse import schema_family
from stockpredictor.extraction.manifest import MANIFEST_NAME, read_rows, sha256_file
from stockpredictor.interim.cnmv_xbrl import (
    PERIOD_MEMBERS,
    Fact,
    XbrlError,
    is_period_fact,
    parse_facts,
)
from stockpredictor.quality import schemas as sc

log = logging.getLogger(__name__)

CODE_VERSION = "fs2.1"
REPO_ROOT = Path(__file__).resolve().parents[3]
REFERENCE_DIR = REPO_ROOT / "data" / "reference"
PREREGISTERED = REPO_ROOT / "configs" / "preregistered.yaml"
FUNDAMENTALS_FILE = "fundamentals_reported.parquet"
FILINGS_FILE = "fundamentals_filings.parquet"
MANIFEST_FILE = "manifest.json"
REPORT_FILE = "quality_report.md"
ISSUERS_FILE = "cnmv_issuers.csv"
FINANCIAL_FILE = "financial_entities.csv"
CONCEPT_MAP_FILE = "taxonomy_concept_map.csv"

APARTADO = {"consolidated": "Consolidado", "individual": "Individual"}
# Conceptos que no tienen sentido para bancos y aseguradoras (ADR 0051: conjunto propio).
FINANCIAL_NOT_APPLICABLE = frozenset(
    {"revenue", "financial_debt", "operating_cash_flow", "depreciation_amortization", "cash"}
)
CUMULATIVE_MEMBERS = frozenset({"AcumuladoActualMiembro", "AcumuladoAnteriorMiembro"})
FINANCIAL_ISSUER_TYPES = frozenset({"EN", "SE"})
CURRENCY_BY_UNIT = {"euro": "EUR", "eur": "EUR"}
# Prioridad entre dos informes del mismo periodo de una misma empresa (emisores sucesores).
_TYPE_PRIORITY_FINANCIAL = {"EN": 0, "SE": 0, "GE": 1}
_TYPE_PRIORITY_OTHER = {"GE": 0, "EN": 1, "SE": 1}


class FundamentalsError(RuntimeError):
    """Entrada ``raw`` o tabla de referencia inconsistente."""


@dataclass(frozen=True)
class FundamentalsParams:
    restatement_rel_tol: float = 1e-3  # diferencia relativa por debajo de la cual no es reexpresión
    max_round_unit: float = 1e6  # unidad de redondeo máxima que se tolera (cifras en millones)
    reserve_years: int = 3  # bloque reservado (preregistered.yaml: final_test_years)
    fallback_days: int = 122  # retraso conservador mínimo (ADR 0051)
    delay_percentile: int = 95


# --- Tablas de referencia -----------------------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    concept: str
    sign: (
        int  # +1, -1 o 0 (valor absoluto: el concepto sale con los dos signos en el mismo informe)
    )


def load_concept_map(
    reference_dir: Path = REFERENCE_DIR,
) -> dict[str, dict[str, dict[str, list[Rule]]]]:
    """``taxonomía -> ámbito -> campo canónico -> componentes`` (varios componentes se suman)."""
    out: dict[str, dict[str, dict[str, list[Rule]]]] = {}
    with (reference_dir / CONCEPT_MAP_FILE).open(encoding="utf8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["canonical_field"] not in sc.FUNDAMENTAL_CONCEPTS:
                raise FundamentalsError(f"campo canónico desconocido: {r['canonical_field']}")
            out.setdefault(r["taxonomy"], {}).setdefault(r["scope"], {}).setdefault(
                r["canonical_field"], []
            ).append(Rule(r["source_concept"], int(r["sign"])))
    return out


def load_issuer_map(reference_dir: Path = REFERENCE_DIR) -> dict[str, str]:
    with (reference_dir / ISSUERS_FILE).open(encoding="utf8", newline="") as fh:
        return {r["issuer_code"]: r["company_id"] for r in csv.DictReader(fh)}


def load_financial_entities(reference_dir: Path = REFERENCE_DIR) -> set[str]:
    path = reference_dir / FINANCIAL_FILE
    if not path.exists():
        raise FundamentalsError(f"falta {path}: es obligatorio antes de calcular fundamentales")
    with path.open(encoding="utf8", newline="") as fh:
        return {r["company_id"] for r in csv.DictReader(fh)}


# --- Lectura del raw ----------------------------------------------------------------------------


@dataclass(frozen=True)
class RawDoc:
    nreg: str
    issuer_code: str
    issuer_type: str
    company_id: str
    period_start: dt.date
    period_end: dt.date
    semester: int
    fiscal_year: int
    published_at: dt.date | None
    xbrl_status: str
    xbrl_file: str
    xbrl_sha256: str

    @property
    def period_type(self) -> str:
        return "half_year" if self.semester == 1 else "year"


def _date(text: str) -> dt.date | None:
    text = (text or "").strip()
    return dt.date.fromisoformat(text) if text else None


def read_raw_documents(
    snapshot_dir: Path, issuer_map: dict[str, str]
) -> tuple[list[RawDoc], dict[str, int]]:
    """Documentos de una instantánea con su emisor traducido a ``company_id``."""
    with (snapshot_dir / "issuers.csv").open(encoding="utf8", newline="") as fh:
        issuers = {r["code"]: r for r in csv.DictReader(fh)}
    manifest = {r["ticker"]: r for r in read_rows(snapshot_dir / MANIFEST_NAME)}
    latest: dict[str, dict[str, str]] = {}
    with (snapshot_dir / "documents.csv").open(encoding="utf8", newline="") as fh:
        for d in csv.DictReader(fh):
            latest[d["nreg"]] = d
    docs: list[RawDoc] = []
    stats = {"documents": len(latest), "unmapped_issuer": 0, "no_period": 0}
    unmapped: set[str] = set()
    for nreg, d in latest.items():
        code = d["issuer_code"]
        company = issuer_map.get(code)
        if company is None:
            stats["unmapped_issuer"] += 1
            unmapped.add(code)
            continue
        ps, pe = _date(d["period_start"]), _date(d["period_end"])
        if ps is None or pe is None or not d["semester"] or not d["fiscal_year"]:
            stats["no_period"] += 1
            continue
        mx = manifest.get(f"xbrl:{nreg}")
        has = d["xbrl_status"] == "ok" and mx is not None and bool(mx["file"])
        docs.append(
            RawDoc(
                nreg=nreg,
                issuer_code=code,
                issuer_type=issuers.get(code, {}).get("issuer_type", ""),
                company_id=company,
                period_start=ps,
                period_end=pe,
                semester=int(d["semester"]),
                fiscal_year=int(d["fiscal_year"]),
                published_at=_date(d["published_at"]),
                xbrl_status=d["xbrl_status"],
                xbrl_file=mx["file"] if has and mx else "",
                xbrl_sha256=mx["sha256"] if has and mx else "",
            )
        )
    stats["unmapped_issuer_codes"] = len(unmapped)
    return docs, stats


# --- Disponibilidad -----------------------------------------------------------------------------


def valid_publication(doc: RawDoc) -> bool:
    """Publicación leída y no anterior al cierre (lo contrario es un dato erróneo, ADR 0054)."""
    return doc.published_at is not None and doc.published_at >= doc.period_end


def conservative_delay_days(docs: list[RawDoc], params: FundamentalsParams) -> tuple[int, dict]:
    """``max(fallback, p95 de retrasos observados antes del bloque reservado)`` (ADR 0051)."""
    published = [d.published_at for d in docs if d.published_at is not None]
    info: dict[str, Any] = {"fallback_days": params.fallback_days, "n_observed": 0}
    if not published:
        return params.fallback_days, info
    latest = max(published)
    cutoff = latest.replace(year=latest.year - params.reserve_years)
    delays = sorted(
        (d.published_at - d.period_end).days  # type: ignore[operator]
        for d in docs
        if valid_publication(d) and d.published_at <= cutoff  # type: ignore[operator]
    )
    info.update(n_observed=len(delays), cutoff=cutoff.isoformat())
    if not delays:
        return params.fallback_days, info
    rank = max(1, math.ceil(params.delay_percentile / 100 * len(delays)))
    p = delays[rank - 1]
    info["percentile_observed_days"] = p
    return max(params.fallback_days, p), info


def availability(doc: RawDoc, delay_days: int) -> tuple[dt.date, bool, str]:
    if valid_publication(doc):
        assert doc.published_at is not None
        return doc.published_at, False, "cnmv_detail"
    return doc.period_end + dt.timedelta(days=delay_days), True, "estimated_conservative"


# --- Extracción de un documento -----------------------------------------------------------------


def _currency(unit: str) -> str | None:
    return CURRENCY_BY_UNIT.get(unit.strip().lower())


def _field_value(
    by_concept: dict[str, list[Fact]],
    rules: list[Rule],
    apartado: str,
    start: dt.date,
    end: dt.date,
) -> tuple[str, float | None, str]:
    """``(estado, valor, detalle)`` de un campo canónico en un periodo y ámbito."""
    total = 0.0
    n_present = 0
    for rule in rules:
        cumulative: set[float] = set()
        other: set[float] = set()
        for f in by_concept.get(rule.concept, ()):
            if f.context.scope not in ("", apartado) or not is_period_fact(f, start, end):
                continue
            if _currency(f.unit) is None:
                return "extraction_error", None, f"unidad desconocida: {f.unit}"
            v = abs(f.value) if rule.sign == 0 else f.value
            (cumulative if CUMULATIVE_MEMBERS & set(f.context.dims) else other).add(v)
        # En un primer semestre el trimestre y el acumulado cubren las mismas fechas; en algunos
        # informes el trimestre va a 0 sin rellenar: el acumulado manda.
        values = cumulative or other
        if len(values) > 1:
            return "extraction_error", None, f"valores en conflicto en {rule.concept}"
        if values:
            n_present += 1
            total += (rule.sign or 1) * next(iter(values))
    if n_present == len(rules):
        return "ok", total, ""
    return "not_reported", None, ""


def extract_document(task: dict[str, Any]) -> dict[str, Any]:
    """Procesa un XBRL (se ejecuta en un proceso hijo). Devuelve datos simples, sin objetos propios."""
    out: dict[str, Any] = {
        "nreg": task["nreg"],
        "parse_status": "ok",
        "error": "",
        "taxonomy": "",
        "own": [],
        "cmp": [],
    }
    path = Path(task["path"])
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != task["sha256"]:
        out.update(parse_status="extraction_error", error="sha256 distinto del manifiesto")
        return out
    try:
        parsed = parse_facts(gzip.decompress(raw), frozenset(task["concepts_all"]))
    except (XbrlError, OSError, EOFError) as exc:
        out.update(parse_status="extraction_error", error=str(exc)[:200])
        return out
    family = schema_family(parsed.schema_refs)
    out["taxonomy"] = family
    rules_by_scope = task["rules"].get(family)
    if rules_by_scope is None:
        out.update(parse_status="extraction_error", error=f"taxonomía sin mapa: {family or '-'}")
        return out
    by_concept: dict[str, list[Fact]] = defaultdict(list)
    for f in parsed.facts:
        by_concept[f.concept].append(f)
    ps, pe = dt.date.fromisoformat(task["period_start"]), dt.date.fromisoformat(task["period_end"])
    for scope, fields in rules_by_scope.items():
        ap = APARTADO[scope]
        for field, comps in fields.items():
            rules = [Rule(c, s) for c, s in comps]
            status, value, detail = _field_value(by_concept, rules, ap, ps, pe)
            out["own"].append((scope, field, status, value, detail))
    # Comparativos: solo periodos que son el periodo de otro informe de la misma empresa.
    known_ends = task["known_ends"]
    for scope, fields in rules_by_scope.items():
        ap = APARTADO[scope]
        for field, comps in fields.items():
            rules = [Rule(c, s) for c, s in comps]
            periods: set[tuple[dt.date | None, dt.date]] = set()
            for r in rules:
                for f in by_concept.get(r.concept, ()):
                    if any(d not in PERIOD_MEMBERS for d in f.context.dims):
                        continue
                    key = (f.context.start, f.context.end)
                    if key == (ps, pe) or (f.context.start is None and f.context.end == pe):
                        continue
                    if f.context.start is None:
                        if f.context.end.isoformat() in known_ends:
                            periods.add(key)
                    elif f"{f.context.start}|{f.context.end}" in task["known_flows"]:
                        periods.add(key)
            for start, end in sorted(periods, key=lambda k: (k[1], k[0] or dt.date.min)):
                # Un saldo (instante) ignora el inicio: ``is_period_fact`` solo compara el fin.
                status, value, _detail = _field_value(by_concept, rules, ap, start or end, end)
                if status == "ok":
                    out["cmp"].append(
                        (scope, field, value, start.isoformat() if start else "", end.isoformat())
                    )
    return out


# --- Versiones ----------------------------------------------------------------------------------


def _round_unit(x: float, max_unit: float) -> float:
    unit = max_unit
    while unit > 1.0 and (x == 0 or abs(x) % unit != 0):
        unit /= 10
    return unit


def differs(a: float, b: float, params: FundamentalsParams) -> bool:
    """¿Es ``b`` una cifra distinta de ``a`` más allá del redondeo y del 0,1 %?"""
    tol = max(
        0.5 * max(_round_unit(a, params.max_round_unit), _round_unit(b, params.max_round_unit)),
        params.restatement_rel_tol * max(abs(a), abs(b)),
    )
    return abs(a - b) > tol


@dataclass
class Obs:
    company_id: str
    scope: str
    period_start: dt.date
    period_end: dt.date
    period_type: str
    fiscal_year: int
    field: str
    status: str
    value: float | None
    filing: str
    issuer_code: str
    taxonomy: str
    available_at: dt.date
    estimated: bool
    source: str
    own: bool


def build_versions(obs: list[Obs], params: FundamentalsParams) -> list[dict[str, Any]]:
    """Convierte observaciones en filas de ``fundamentals_reported`` con sus versiones."""
    groups: dict[tuple, list[Obs]] = defaultdict(list)
    for o in obs:
        groups[(o.company_id, o.scope, o.period_end, o.period_type, o.field)].append(o)
    rows: list[dict[str, Any]] = []
    for key in sorted(groups):
        seq = sorted(groups[key], key=lambda o: (o.available_at, not o.own, o.filing))
        first = seq[0]
        first_value = first.value if first.status == "ok" else None
        emitted: Obs | None = None
        version = 0
        for o in seq:
            if emitted is None:
                emit = True
            else:
                emit = (
                    o.status == "ok"
                    and (emitted.value is None or differs(emitted.value, o.value, params))  # type: ignore[arg-type]
                )
            if not emit:
                continue
            rows.append(
                {
                    "company_id": o.company_id,
                    "issuer_code": o.issuer_code,
                    "scope": o.scope,
                    "period_start": o.period_start,
                    "period_end": o.period_end,
                    "period_type": o.period_type,
                    "fiscal_year": o.fiscal_year,
                    "concept": o.field,
                    "version": version,
                    "value": o.value if o.status == "ok" else None,
                    "value_status": o.status,
                    "currency": "EUR",
                    "available_at": o.available_at,
                    "available_at_estimated": o.estimated,
                    "available_at_source": o.source,
                    "source_filing_id": o.filing,
                    "taxonomy": o.taxonomy,
                    "is_restated": version > 0,
                    "first_release_value": first_value,
                    "is_test_data": False,
                }
            )
            emitted = o
            version += 1
    return rows


# --- Orquestación -------------------------------------------------------------------------------


def _present_scopes(own: list[tuple]) -> set[str]:
    """Ámbitos con algún hecho en el informe (ok o con error); sin hechos no hay ámbito."""
    return {s for s, _f, st, _v, _d in own if st in ("ok", "extraction_error")}


def _priority(doc: RawDoc, financial: set[str]) -> tuple[int, dt.date, str]:
    table = _TYPE_PRIORITY_FINANCIAL if doc.company_id in financial else _TYPE_PRIORITY_OTHER
    return (table.get(doc.issuer_type, 9), doc.published_at or dt.date.max, doc.nreg)


def resolve_overlaps(docs: list[RawDoc], financial: set[str]) -> dict[str, str]:
    """Informes del mismo periodo y empresa de emisores distintos: manda uno (``nreg`` -> ganador)."""
    groups: dict[tuple, list[RawDoc]] = defaultdict(list)
    for d in docs:
        groups[(d.company_id, d.period_end, d.period_type)].append(d)
    superseded: dict[str, str] = {}
    for g in groups.values():
        if len(g) > 1:
            g.sort(key=lambda d: _priority(d, financial))
            for loser in g[1:]:
                superseded[loser.nreg] = g[0].nreg
    return superseded


def check_financial_coverage(docs: list[RawDoc], financial: set[str]) -> None:
    """Todo emisor de banca o seguros debe estar en ``financial_entities.csv``."""
    missing = sorted(
        {d.company_id for d in docs if d.issuer_type in FINANCIAL_ISSUER_TYPES} - financial
    )
    if missing:
        raise FundamentalsError(
            f"emisores EN/SE sin fila en {FINANCIAL_FILE} (regla de entidades financieras): {missing}"
        )


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def interim_hash(inputs: dict[str, Any], params: FundamentalsParams) -> str:
    blob = json.dumps(
        {
            "code_version": CODE_VERSION,
            "schema_version": sc.FUNDAMENTALS_SCHEMA_VERSION,
            "params": asdict(params),
            "inputs": inputs,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _load_params(params: FundamentalsParams | None) -> FundamentalsParams:
    if params is not None:
        return params
    pre = yaml.safe_load(PREREGISTERED.read_text(encoding="utf8"))
    cd = pre["phase2_signal"]["availability"]["conservative_delay"]
    return FundamentalsParams(
        reserve_years=int(pre["final_test_years"]),
        fallback_days=int(cd["fallback_days"]),
        delay_percentile=int(cd["percentile"]),
    )


def build_interim_fundamentals(
    raw_dir: Path,
    out_dir: Path,
    snapshot: str,
    params: FundamentalsParams | None = None,
    reference_dir: Path = REFERENCE_DIR,
    as_of: dt.date | None = None,
    workers: int | None = None,
) -> Path:
    """Construye ``<out_dir>/<hash>/`` y devuelve su ruta (escritura atómica)."""
    params = _load_params(params)
    as_of = as_of or dt.datetime.now(dt.UTC).date()
    snap_dir = raw_dir / "fundamentals" / "cnmv" / snapshot
    concept_map = load_concept_map(reference_dir)
    issuer_map = load_issuer_map(reference_dir)
    financial = load_financial_entities(reference_dir)
    docs, stats = read_raw_documents(snap_dir, issuer_map)
    check_financial_coverage(docs, financial)
    delay, delay_info = conservative_delay_days(docs, params)
    superseded = resolve_overlaps(docs, financial)

    rules_payload = {
        fam: {
            scope: {field: [(r.concept, r.sign) for r in rs] for field, rs in fields.items()}
            for scope, fields in by_scope.items()
        }
        for fam, by_scope in concept_map.items()
    }
    concepts_all = sorted(
        {
            r.concept
            for by in concept_map.values()
            for f in by.values()
            for rs in f.values()
            for r in rs
        }
    )
    by_company: dict[str, list[RawDoc]] = defaultdict(list)
    for d in docs:
        by_company[d.company_id].append(d)

    tasks: list[dict[str, Any]] = []
    for d in docs:
        if not d.xbrl_file or d.nreg in superseded:
            continue
        peers = [p for p in by_company[d.company_id] if p.nreg not in superseded]
        tasks.append(
            {
                "nreg": d.nreg,
                "path": str(snap_dir / d.xbrl_file),
                "sha256": d.xbrl_sha256,
                "period_start": d.period_start.isoformat(),
                "period_end": d.period_end.isoformat(),
                "rules": rules_payload,
                "concepts_all": concepts_all,
                "known_flows": {f"{p.period_start}|{p.period_end}": p.period_type for p in peers},
                "known_ends": {p.period_end.isoformat(): p.period_type for p in peers},
            }
        )
    log.info(
        "%d documentos, %d con XBRL por procesar (retraso conservador %d días)",
        len(docs),
        len(tasks),
        delay,
    )
    results: dict[str, dict[str, Any]] = {}
    n_workers = workers or min(4, os.cpu_count() or 1)
    with cf.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for i, item in enumerate(ex.map(extract_document, tasks, chunksize=4), 1):
            results[item["nreg"]] = item
            if i % 200 == 0:
                log.info("procesados %d/%d", i, len(tasks))

    peers_info: dict[str, dict[tuple, RawDoc]] = {}
    for company, ds in by_company.items():
        peers_info[company] = {
            (p.period_start, p.period_end): p for p in ds if p.nreg not in superseded
        }
    obs: list[Obs] = []
    filings: list[dict[str, Any]] = []
    for d in docs:
        at, estimated, source = availability(d, delay)
        res = results.get(d.nreg)
        if d.nreg in superseded:
            status, err, tax, scopes = "ok", "", "", ""
        elif res is None:
            status, err, tax, scopes = "no_xbrl", d.xbrl_status, "", ""
        else:
            status, err, tax = res["parse_status"], res["error"], res["taxonomy"]
            scopes = ",".join(sorted(_present_scopes(res["own"])))
        filings.append(
            {
                "source_filing_id": d.nreg,
                "company_id": d.company_id,
                "issuer_code": d.issuer_code,
                "issuer_type": d.issuer_type,
                "period_start": d.period_start,
                "period_end": d.period_end,
                "period_type": d.period_type,
                "fiscal_year": d.fiscal_year,
                "published_at": d.published_at,
                "available_at": at,
                "available_at_estimated": estimated,
                "available_at_source": source,
                "taxonomy": tax,
                "parse_status": status,
                "parse_error": err,
                "scopes": scopes,
                "superseded_by": superseded.get(d.nreg, ""),
                "is_test_data": False,
            }
        )
        if res is None or res["parse_status"] != "ok":
            continue
        is_fin = d.company_id in financial
        scopes_ok = _present_scopes(res["own"])
        for scope, field, st, value, _detail in res["own"]:
            if scope not in scopes_ok:
                continue
            if is_fin and field in FINANCIAL_NOT_APPLICABLE:
                st, value = "not_applicable", None
            obs.append(
                Obs(
                    d.company_id,
                    scope,
                    d.period_start,
                    d.period_end,
                    d.period_type,
                    d.fiscal_year,
                    field,
                    st,
                    value,
                    d.nreg,
                    d.issuer_code,
                    res["taxonomy"],
                    at,
                    estimated,
                    source,
                    True,
                )
            )
        have = {(s, f) for s, f, *_ in res["own"]}
        for scope in scopes_ok:  # campos sin regla en la familia: no aplican o no se reportan
            for field in sc.FUNDAMENTAL_CONCEPTS:
                if (scope, field) in have:
                    continue
                st = (
                    "not_applicable"
                    if is_fin and field in FINANCIAL_NOT_APPLICABLE
                    else "not_reported"
                )
                obs.append(
                    Obs(
                        d.company_id,
                        scope,
                        d.period_start,
                        d.period_end,
                        d.period_type,
                        d.fiscal_year,
                        field,
                        st,
                        None,
                        d.nreg,
                        d.issuer_code,
                        res["taxonomy"],
                        at,
                        estimated,
                        source,
                        True,
                    )
                )
        # Comparativos: el periodo destino es el de otro informe de la misma empresa.
        for scope, field, value, start_s, end_s in res["cmp"]:
            if scope not in scopes_ok or (is_fin and field in FINANCIAL_NOT_APPLICABLE):
                continue
            end = dt.date.fromisoformat(end_s)
            target: RawDoc | None = None
            if start_s:
                target = peers_info[d.company_id].get((dt.date.fromisoformat(start_s), end))
            else:
                cands = [p for (s, e), p in peers_info[d.company_id].items() if e == end]
                target = cands[0] if len(cands) == 1 else None
            if target is None or target.nreg == d.nreg:
                continue
            obs.append(
                Obs(
                    d.company_id,
                    scope,
                    target.period_start,
                    target.period_end,
                    target.period_type,
                    target.fiscal_year,
                    field,
                    "ok",
                    value,
                    d.nreg,
                    d.issuer_code,
                    res["taxonomy"],
                    at,
                    estimated,
                    source,
                    False,
                )
            )
    rows = build_versions(obs, params)
    reported = pl.DataFrame(rows, schema=sc.FUNDAMENTALS_COLUMNS).sort(
        "company_id", "scope", "period_end", "period_type", "concept", "version"
    )
    filings_df = pl.DataFrame(filings, schema=sc.FILINGS_COLUMNS).sort(
        "company_id", "period_end", "source_filing_id"
    )
    res_c = sc.validate_fundamentals_reported(reported, as_of)
    sc.validate_fundamentals_filings(filings_df, as_of)
    summary = quality_summary(reported, filings_df, stats, delay, delay_info)
    inputs = {
        "snapshot": snapshot,
        "manifest_sha256": sha256_file(snap_dir / MANIFEST_NAME),
        "documents_sha256": sha256_file(snap_dir / "documents.csv"),
        "reference": {
            n: sha256_file(reference_dir / n)
            for n in (ISSUERS_FILE, FINANCIAL_FILE, CONCEPT_MAP_FILE)
        },
    }
    h = interim_hash(inputs, params)
    final = out_dir / h
    tmp = out_dir / f".{h}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    reported.write_parquet(tmp / FUNDAMENTALS_FILE)
    filings_df.write_parquet(tmp / FILINGS_FILE)
    (tmp / REPORT_FILE).write_text(render_report(summary, res_c.warnings, h), encoding="utf8")
    manifest = {
        "interim_hash": h,
        "code_version": CODE_VERSION,
        "schema_version": sc.FUNDAMENTALS_SCHEMA_VERSION,
        "params": asdict(params),
        "conservative_delay_days": delay,
        "inputs": inputs,
        "outputs": {
            FUNDAMENTALS_FILE: {
                "rows": reported.height,
                "sha256": sha256_file(tmp / FUNDAMENTALS_FILE),
            },
            FILINGS_FILE: {"rows": filings_df.height, "sha256": sha256_file(tmp / FILINGS_FILE)},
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


# --- Calidad ------------------------------------------------------------------------------------


def quality_summary(
    reported: pl.DataFrame,
    filings: pl.DataFrame,
    stats: dict[str, int],
    delay: int,
    delay_info: dict[str, Any],
) -> dict[str, Any]:
    active = filings.filter(pl.col("superseded_by") == "")
    base = reported.filter(pl.col("version") == 0)
    # Identidad contable: activo frente a pasivo + patrimonio (primera versión, ámbito y informe).
    pivot = (
        base.filter(pl.col("concept").is_in(["total_assets", "total_liabilities_equity"]))
        .filter(pl.col("value_status") == "ok")
        .pivot(on="concept", index=["source_filing_id", "scope"], values="value")
    )
    identity = {"checked": 0, "failed": 0}
    if {"total_assets", "total_liabilities_equity"} <= set(pivot.columns):
        both = pivot.drop_nulls(["total_assets", "total_liabilities_equity"])
        bad = both.filter(
            (pl.col("total_assets") - pl.col("total_liabilities_equity")).abs()
            > sc.IDENTITY_WARN_REL_TOL * pl.col("total_assets").abs().clip(lower_bound=1.0)
        )
        identity = {"checked": both.height, "failed": bad.height}
    status_by_concept = (
        base.group_by("concept", "value_status")
        .agg(pl.len().alias("n"))
        .sort("concept", "value_status")
    )
    delays = active.filter(~pl.col("available_at_estimated")).select(
        (pl.col("available_at") - pl.col("period_end")).dt.total_days().alias("d")
    )["d"]
    restated = reported.filter(pl.col("is_restated"))
    return {
        "raw": stats,
        "filings_total": filings.height,
        "filings_superseded": filings.height - active.height,
        "filings_by_parse_status": {
            r["parse_status"]: r["n"]
            for r in active.group_by("parse_status").agg(pl.len().alias("n")).iter_rows(named=True)
        },
        "filings_available_at_estimated": int(active["available_at_estimated"].sum()),
        "filings_by_taxonomy": {
            r["taxonomy"] or "-": r["n"]
            for r in active.filter(pl.col("parse_status") == "ok")
            .group_by("taxonomy")
            .agg(pl.len().alias("n"))
            .sort("taxonomy")
            .iter_rows(named=True)
        },
        "conservative_delay_days": delay,
        "conservative_delay_info": delay_info,
        "observed_delay_days": {
            "n": delays.len(),
            "p05": delays.quantile(0.05),
            "median": delays.median(),
            "p95": delays.quantile(0.95),
        },
        "rows": reported.height,
        "rows_first_version": base.height,
        "rows_restated": restated.height,
        "filings_with_restated_values": restated["source_filing_id"].n_unique(),
        "restated_by_concept": {
            r["concept"]: r["n"]
            for r in restated.group_by("concept")
            .agg(pl.len().alias("n"))
            .sort("concept")
            .iter_rows(named=True)
        },
        "status_by_concept": [
            {"concept": r["concept"], "status": r["value_status"], "n": r["n"]}
            for r in status_by_concept.iter_rows(named=True)
        ],
        "balance_identity": identity,
        "scopes": {
            r["scope"]: r["n"]
            for r in base.filter(pl.col("concept") == "total_assets")
            .filter(pl.col("value_status") == "ok")
            .group_by("scope")
            .agg(pl.len().alias("n"))
            .iter_rows(named=True)
        },
    }


def render_report(summary: dict[str, Any], warnings: pl.DataFrame, interim_hash_: str) -> str:
    s = summary
    d = s["observed_delay_days"]
    lines = [
        f"# Calidad del interim de fundamentales `{interim_hash_}`",
        "",
        f"Versión de código `{CODE_VERSION}`, contrato `{sc.FUNDAMENTALS_SCHEMA_VERSION}`. Cifras medidas sobre la instantánea indicada en el manifiesto.",
        "",
        "## Informes (filings)",
        "",
        f"- Documentos leídos del raw: {s['raw'].get('documents')} (sin `company_id`: {s['raw'].get('unmapped_issuer')}; sin periodo: {s['raw'].get('no_period')}).",
        f"- Informes en la tabla: {s['filings_total']} ({s['filings_superseded']} desplazados por otro emisor de la misma empresa y periodo).",
        f"- Estado de lectura: {s['filings_by_parse_status']}.",
        f"- Con `available_at` estimado (publicación ausente o anterior al cierre): {s['filings_available_at_estimated']}.",
        f"- Retraso de publicación observado (informes con fecha real, n = {d['n']}): p5 {d['p05']}, mediana {d['median']}, p95 {d['p95']} días. Retraso conservador aplicado: **{s['conservative_delay_days']} días** ({s['conservative_delay_info']}).",
        f"- Taxonomías leídas: {s['filings_by_taxonomy']}.",
        "",
        "## Valores",
        "",
        f"- Filas: {s['rows']} ({s['rows_first_version']} primeras versiones; {s['rows_restated']} versiones posteriores por reexpresión en {s['filings_with_restated_values']} informes).",
        f"- Reexpresiones por concepto: {s['restated_by_concept']}.",
        f"- Identidad contable (activo = pasivo + patrimonio, tolerancia {sc.IDENTITY_WARN_REL_TOL:.1%}): {s['balance_identity']['failed']} de {s['balance_identity']['checked']} no cuadran.",
        f"- Informes con activo por ámbito: {s['scopes']}.",
        "",
        "| concepto | estado | n (primera versión) |",
        "|---|---|---|",
    ]
    lines += [f"| {r['concept']} | {r['status']} | {r['n']} |" for r in s["status_by_concept"]]
    lines += ["", "## Avisos de contrato (no bloquean)", ""]
    if warnings.height:
        lines += ["| check | columna | casos |", "|---|---|---|"]
        lines += [f"| {c} | {col} | {n} |" for c, col, n in warnings.iter_rows()]
    else:
        lines.append("Ninguno.")
    return "\n".join(lines) + "\n"
