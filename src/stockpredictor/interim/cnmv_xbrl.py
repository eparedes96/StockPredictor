"""Lectura de hechos numéricos del XBRL de instancia del IPP de la CNMV (FS-2, ADR 0055).

Solo interpreta estructura (contextos, periodos, ámbito y dimensiones), no conceptos: qué significa
cada concepto lo decide ``data/reference/taxonomy_concept_map.csv``.

* Ámbito individual/consolidado: en las taxonomías 2016 y 2019 lo da el rango del código (``I0xxx``
  individual, ``I1xxx`` consolidado), en la de 2008 el escenario ``Apartado``.
* Un hecho es del periodo de un documento cuando su contexto cubre exactamente ese periodo
  (instante en ``period_end`` para saldos, ``period_start``-``period_end`` para flujos).
* Hechos con dimensiones distintas de las de periodo (p. ej. desglose por reserva) se descartan:
  el total de la partida no lleva más dimensión que la del miembro de periodo.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_NS_RE = re.compile(r"^\{([^}]*)\}(.*)$")
XBRLI = "http://www.xbrl.org/2003/instance"
# Miembros que solo señalan a qué periodo del informe pertenece el hecho (no son un desglose).
PERIOD_MEMBERS = frozenset(
    {
        "PeriodoActualMiembro",
        "PeriodoAnteriorMiembro",
        "PeriodoCierreAnteriorMiembro",
        "PeriodoCorrienteActualMiembro",
        "PeriodoCorrienteAnteriorMiembro",
        "AcumuladoActualMiembro",
        "AcumuladoAnteriorMiembro",
        "TotalMiembro",
        "ImporteMiembro",  # taxonomía 2016: importe (frente a PorcentajeMiembro, que no se admite)
    }
)


class XbrlError(ValueError):
    """XBRL ilegible (no es XML o está mal formado)."""


@dataclass(frozen=True)
class Context:
    start: dt.date | None
    end: dt.date  # fin del periodo o instante
    scope: str  # "Individual" | "Consolidado" | "" (la taxonomía no lo dice aquí)
    dims: tuple[str, ...]  # miembros explícitos sin prefijo (ordenados)


@dataclass(frozen=True)
class Fact:
    concept: str
    context: Context
    unit: str
    value: float


def _date(text: str | None) -> dt.date | None:
    if not text:
        return None
    return dt.date.fromisoformat(text.strip()[:10])


def _parse_context(el: ET.Element) -> Context | None:
    start = end = instant = None
    scope = ""
    dims: list[str] = []
    for node in el.iter():
        m = _NS_RE.match(node.tag)
        local = m[2] if m else node.tag
        text = (node.text or "").strip()
        if local == "startDate":
            start = _date(text)
        elif local == "endDate":
            end = _date(text)
        elif local == "instant":
            instant = _date(text)
        elif local == "Apartado":
            scope = text
        elif local == "explicitMember":
            dims.append(text.rsplit(":", 1)[-1])
        elif local == "typedMember":
            dims.append("typed:" + (node.tag if m is None else m[2]))
    final = instant if instant is not None else end
    if final is None:
        return None
    return Context(None if instant is not None else start, final, scope, tuple(sorted(dims)))


@dataclass(frozen=True)
class ParsedXbrl:
    facts: list[Fact]
    schema_refs: tuple[str, ...]  # puntos de entrada de la taxonomía (``schemaRef``)


def parse_facts(data: bytes, concepts: frozenset[str] | None = None) -> ParsedXbrl:
    """Hechos numéricos (con ``unitRef`` y valor); ``concepts`` limita los nombres locales."""
    if not data.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<"):
        raise XbrlError("el contenido no es XML")
    contexts: dict[str, Context | None] = {}
    facts: list[Fact] = []
    refs: list[str] = []
    try:
        for _event, el in ET.iterparse(io.BytesIO(data), events=("end",)):
            m = _NS_RE.match(el.tag)
            ns, local = (m[1], m[2]) if m else ("", el.tag)
            if ns == XBRLI:
                if local == "context":
                    contexts[el.get("id", "")] = _parse_context(el)
                    el.clear()
                continue
            if local == "schemaRef":
                href = el.get("{http://www.w3.org/1999/xlink}href")
                if href:
                    refs.append(href)
            cref = el.get("contextRef")
            if cref is None:
                continue
            unit = el.get("unitRef")
            text = (el.text or "").strip()
            if unit and text and (concepts is None or local in concepts):
                ctx = contexts.get(cref)
                if ctx is not None:
                    try:
                        facts.append(Fact(local, ctx, unit, float(text)))
                    except ValueError:
                        pass
            el.clear()
    except ET.ParseError as exc:
        raise XbrlError(f"XML mal formado: {exc}") from exc
    return ParsedXbrl(facts, tuple(refs))


def is_period_fact(fact: Fact, period_start: dt.date, period_end: dt.date) -> bool:
    """El hecho es del periodo del informe: instante o duración exactos y sin desglose."""
    ctx = fact.context
    if any(d not in PERIOD_MEMBERS for d in ctx.dims):
        return False
    if ctx.start is None:
        return ctx.end == period_end
    return ctx.start == period_start and ctx.end == period_end
