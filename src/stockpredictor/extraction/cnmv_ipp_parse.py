"""Parseo de las páginas del IPP de la CNMV (WebForms) y escaneo ligero del XBRL de instancia.

Solo biblioteca estándar. Nada de red: recibe texto o bytes y devuelve estructuras. Si la página no
tiene la forma esperada lanza ``IppParseError`` (respuesta anómala: el extractor para, ADR 0054).
"""

from __future__ import annotations

import datetime as dt
import html as htmllib
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

_INPUT_RE = re.compile(r"<input\b[^>]*>", re.I)
_OPTION_RE = re.compile(r'<option\b[^>]*value="([^"]*)"[^>]*>([^<]*)', re.I)
_PERIOD_LABEL_RE = re.compile(r"^(Primer|Segundo)\s+Semestre\s+(\d{4})$", re.I)
_GUID_RE = re.compile(r"descargaxbrlipp\.ashx\?t=(\{[0-9a-fA-F-]+\})")
_NS_RE = re.compile(r"^\{([^}]*)\}(.*)$")


class IppParseError(ValueError):
    """La respuesta no tiene la forma esperada (posible bloqueo o cambio de formato)."""


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag, re.I)
    return htmllib.unescape(m.group(1)) if m else None


def hidden_fields(page: str) -> dict[str, str]:
    """Campos ocultos de WebForms (``__VIEWSTATE``, ``__EVENTVALIDATION``, ...)."""
    out: dict[str, str] = {}
    for tag in _INPUT_RE.findall(page):
        if (_attr(tag, "type") or "").lower() != "hidden":
            continue
        name = _attr(tag, "name")
        if name:
            out[name] = _attr(tag, "value") or ""
    return out


def _select_options(page: str, select_name: str) -> list[tuple[str, str]] | None:
    m = re.search(
        rf'<select\b[^>]*name="{re.escape(select_name)}"[^>]*>(.*?)</select>', page, re.S | re.I
    )
    if not m:
        return None
    return [(htmllib.unescape(v), htmllib.unescape(t).strip()) for v, t in _OPTION_RE.findall(m[1])]


@dataclass(frozen=True)
class Issuer:
    code: str  # ``CIF#tipo`` tal cual (con el espacio interno de algunos CIF)
    name: str
    issuer_type: str  # GE | EN | SE | SO | ...
    cif: str


def parse_issuers(page: str) -> list[Issuer]:
    ops = _select_options(page, "wArbol$drpEntidades")
    if not ops:
        raise IppParseError("sin lista de emisores (wArbol$drpEntidades)")
    out = []
    for value, name in ops:
        if "#" not in value:
            continue
        cif, typ = value.rsplit("#", 1)
        out.append(Issuer(code=value, name=name, issuer_type=typ.strip(), cif=cif.strip()))
    if not out:
        raise IppParseError("lista de emisores vacía")
    return out


@dataclass(frozen=True)
class PeriodRef:
    nreg: str
    label: str
    semester: int | None
    fiscal_year: int | None


def parse_periods(page: str) -> list[PeriodRef]:
    """Periodos de un emisor. Lista vacía válida solo si el desplegable existe y está vacío."""
    ops = _select_options(page, "wArbol$drpPeriodosEnt")
    if ops is None:
        raise IppParseError("sin desplegable de periodos (wArbol$drpPeriodosEnt)")
    out = []
    for nreg, label in ops:
        if not nreg.strip():
            continue
        m = _PERIOD_LABEL_RE.match(label)
        sem = (1 if m[1].lower() == "primer" else 2) if m else None
        out.append(PeriodRef(nreg.strip(), label, sem, int(m[2]) if m else None))
    return out


@dataclass(frozen=True)
class Detail:
    period_start: dt.date
    period_end: dt.date
    semester: int
    fiscal_year: int
    cif: str
    published_at: dt.date  # fecha de registro/publicación de la página de detalle
    xbrl_guid: str  # vacío si el documento no tiene XBRL
    has_pdf: bool


def _span_text(page: str, suffix: str) -> str | None:
    m = re.search(rf'<span[^>]*id="[^"]*{suffix}"[^>]*>([^<]*)</span>', page)
    return htmllib.unescape(m[1]).strip() if m else None


def _dmy(text: str | None, what: str) -> dt.date:
    if not text:
        raise IppParseError(f"falta {what}")
    try:
        d, m, y = text.split("/")
        return dt.date(int(y), int(m), int(d))
    except ValueError as exc:
        raise IppParseError(f"{what} no es dd/mm/aaaa: {text!r}") from exc


def parse_detail(page: str) -> Detail:
    start = _dmy(_span_text(page, "lblInicioPeriodo"), "inicio de periodo")
    end = _dmy(_span_text(page, "lblFinPeriodo"), "fin de periodo")
    pub = _dmy(_span_text(page, "lblPublicacion"), "publicación")
    sem = _span_text(page, "lblSemestre")
    year = _span_text(page, "lblEjercicio")
    ym = re.match(r"^(\d{4})(?:\s*-\s*\d{4})?$", year or "")  # ejercicio partido: 2025-2026
    if not (sem and sem.isdigit() and ym):
        raise IppParseError(f"semestre/ejercicio ilegibles: {sem!r}/{year!r}")
    guid = _GUID_RE.search(page)
    return Detail(
        period_start=start,
        period_end=end,
        semester=int(sem),
        fiscal_year=int(ym[1]),
        cif=_span_text(page, "lblNIF") or "",
        published_at=pub,
        xbrl_guid=guid[1] if guid else "",
        has_pdf='id="ctl00_ContentPrincipal_hlInforme"' in page,
    )


@dataclass
class XbrlScan:
    taxonomy: str  # espacio de nombres de la taxonomía propia del emisor (CNMV)
    n_facts: int = 0
    n_numeric: int = 0
    n_nil: int = 0
    n_contexts: int = 0
    units: tuple[str, ...] = ()
    concept_counts: dict[str, int] = field(default_factory=dict)  # ``local`` -> nº de hechos
    schema_refs: tuple[str, ...] = ()  # puntos de entrada de la taxonomía (``schemaRef``)


def scan_xbrl(data: bytes) -> XbrlScan:
    """Cuenta hechos del XBRL de instancia sin interpretar conceptos (eso es FS-2)."""
    if not data.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
        raise IppParseError("el contenido no es XML")
    ns_seen: dict[str, int] = {}
    scan = XbrlScan(taxonomy="")
    units: set[str] = set()
    refs: list[str] = []
    try:
        for _event, el in ET.iterparse(io.BytesIO(data), events=("end",)):
            m = _NS_RE.match(el.tag)
            ns, local = (m[1], m[2]) if m else ("", el.tag)
            if ns.endswith("/2003/instance"):
                if local == "context":
                    scan.n_contexts += 1
                elif local == "unit":
                    uid = el.get("id")
                    if uid:
                        units.add(uid)
                el.clear()
                continue
            if local == "schemaRef":
                href = el.get("{http://www.w3.org/1999/xlink}href")
                if href:
                    refs.append(href)
            if "contextRef" in el.attrib:
                scan.n_facts += 1
                ns_seen[ns] = ns_seen.get(ns, 0) + 1
                scan.concept_counts[local] = scan.concept_counts.get(local, 0) + 1
                nil = el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true"
                if nil:
                    scan.n_nil += 1
                if "unitRef" in el.attrib and not nil:
                    scan.n_numeric += 1
            el.clear()
    except ET.ParseError as exc:
        raise IppParseError(f"XML mal formado: {exc}") from exc
    if not scan.n_contexts and not scan.n_facts:
        raise IppParseError("XBRL sin contextos ni hechos")
    scan.units = tuple(sorted(units))
    scan.schema_refs = tuple(refs)
    scan.taxonomy = max(ns_seen, key=lambda k: ns_seen[k]) if ns_seen else ""
    return scan


def schema_family(refs: tuple[str, ...]) -> str:
    """Nombre corto del punto de entrada: ``.../ipp_ge_2019-01-01.xsd`` -> ``ipp_ge_2019-01-01``."""
    names = sorted({r.rsplit("/", 1)[-1].removesuffix(".xsd").removesuffix(".XSD") for r in refs})
    return "+".join(names)


def taxonomy_family(namespace: str) -> str:
    """Familia/época legible de un espacio de nombres: ``ipp/ge/2019-01-01`` -> ``ipp_ge_2019``."""
    m = re.search(r"cnmv\.es/(?:xbrl/)?ipp/([a-z]+)(?:/\d+-\d{4})?/(\d{4})-\d{2}-\d{2}", namespace)
    if not m:
        return namespace or "desconocida"
    return f"ipp_{m[1]}_{m[2]}"
