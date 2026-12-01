"""Extractor del IPP de la CNMV (FS-1): parser, caché y parada con fixtures recortadas. Sin red."""

import datetime as dt
import gzip
from pathlib import Path

import pytest

from stockpredictor.extraction import cnmv_ipp as ci
from stockpredictor.extraction import cnmv_ipp_parse as cp
from stockpredictor.extraction.manifest import read_rows
from stockpredictor.extraction.yahoo import HttpResult, RunAborted

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "cnmv_ipp"
ISSUERS = (FIX / "issuers.html").read_bytes()
PERIODS = (FIX / "periods.html").read_bytes()
DETAIL = (FIX / "detail.html").read_bytes()
XBRL = b"""\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:link="http://www.xbrl.org/2003/linkbase"
 xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:ipp_ge="http://www.cnmv.es/xbrl/ipp/ge/2019-01-01"

 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<link:schemaRef xlink:type="simple" xlink:href="http://www.cnmv.es/xbrl/ipp/ge/2019-01-01/ipp_ge_2019-01-01.xsd"/>
<xbrli:context id="c1"><xbrli:entity>
<xbrli:identifier scheme="x">A</xbrli:identifier></xbrli:entity>
<xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:unit id="EUR"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
<ipp_ge:I1100 contextRef="c1" unitRef="EUR" decimals="-3">11759000000</ipp_ge:I1100>
<ipp_ge:I0100 contextRef="c1" xsi:nil="true"/>
<ipp_ge:I9999 contextRef="c1">texto</ipp_ge:I9999>
</xbrli:xbrl>"""
GUID = "{6846f301-1a9f-49b0-b304-a12effc7523c}"


def res(status, body=b"", headers=None):
    return HttpResult(status, body, headers or {})


class Site:
    """Servidor falso: responde según método y URL; cuenta las peticiones."""

    def __init__(self, detail=DETAIL, xbrl=XBRL, detail_status=200):
        self.calls: list[tuple[str, str]] = []
        self.detail, self.xbrl, self.detail_status = detail, xbrl, detail_status

    def __call__(self, method, url, form):
        self.calls.append((method, url))
        if method == "GET" and url == ci.IPP_URL:
            return res(200, ISSUERS)
        if method == "POST":
            if form and form.get("wArbol$drpModoBusqueda") == "3":
                return res(200, ISSUERS)
            return res(200, PERIODS)
        if "detalleifialdia" in url:
            return res(self.detail_status, self.detail if self.detail_status == 200 else b"x")
        if "descargaxbrlipp" in url:
            return res(200, self.xbrl)
        return res(404)


def make_client(transport, **kw):
    s = ci.IppSettings(min_interval=0, jitter=0, backoff_base=0, **kw)
    return ci.IppClient(transport, s, sleep=lambda _x: None)


def test_hidden_fields_and_issuers():
    page = ISSUERS.decode()
    assert cp.hidden_fields(page) == {"__VIEWSTATE": "vs", "__EVENTVALIDATION": "ev&x"}
    its = cp.parse_issuers(page)
    assert (
        its[0].code == "A70302039 #EN" and its[0].issuer_type == "EN" and its[0].cif == "A70302039"
    )
    assert "LIQUIDACIÓN" in its[1].name  # entidades HTML decodificadas
    with pytest.raises(cp.IppParseError):
        cp.parse_issuers("<html>bloqueado</html>")


def test_parse_periods():
    ps = cp.parse_periods(PERIODS.decode())
    assert [p.nreg for p in ps][:2] == ["2026103827", "2026029740"]
    assert (ps[1].semester, ps[1].fiscal_year) == (2, 2025)
    with pytest.raises(cp.IppParseError):
        cp.parse_periods("<html></html>")


def test_parse_detail_real_fixture():
    d = cp.parse_detail(DETAIL.decode())
    assert d.period_start == dt.date(2025, 1, 1) and d.period_end == dt.date(2025, 12, 31)
    assert d.published_at == dt.date(2026, 2, 26) and (d.semester, d.fiscal_year) == (2, 2025)
    assert d.xbrl_guid == GUID and d.cif == "A-48027056"
    with pytest.raises(cp.IppParseError):
        cp.parse_detail("<html>Error</html>")


def test_scan_xbrl():
    s = cp.scan_xbrl(XBRL)
    assert (s.n_facts, s.n_numeric, s.n_nil, s.n_contexts) == (3, 1, 1, 1)
    assert s.units == ("EUR",) and s.taxonomy == "http://www.cnmv.es/xbrl/ipp/ge/2019-01-01"
    assert cp.schema_family(s.schema_refs) == "ipp_ge_2019-01-01"
    assert cp.taxonomy_family(s.taxonomy) == "ipp_ge_2019"
    with pytest.raises(cp.IppParseError):
        cp.scan_xbrl(b"<html>no es xbrl</html>")
    with pytest.raises(cp.IppParseError):
        cp.scan_xbrl(b"hola")


def test_download_cache_and_resume(tmp_path):
    site = Site()
    s1 = ci.download_snapshot(tmp_path, "t", make_client(site), max_issuers=1)
    # 4 periodos listados: 2 con detalle y XBRL, 2 sin detalle (400).
    # La fixture de detalle es la misma para todos; da igual: cuenta lo pedido.
    assert s1.issuers_done == 1 and s1.periods_listed == 4 and s1.failed == 0
    sdir = ci.snapshot_dir(tmp_path, "t")
    rows = {r["ticker"]: r for r in read_rows(sdir / "manifest.csv")}
    assert rows["xbrl:2026103827"]["status"] == "ok"
    raw = gzip.decompress((sdir / rows["xbrl:2026103827"]["file"]).read_bytes())
    assert raw == XBRL and rows["xbrl:2026103827"]["sha256"]
    docs = ci.read_csv(sdir / "documents.csv")
    assert len(docs) == 4 and docs[0]["published_at"] == "2026-02-26"
    n = len(site.calls)
    s2 = ci.download_snapshot(tmp_path, "t", make_client(site), max_issuers=1)
    assert s2.ok == 0 and s2.cached > 0
    new_calls = site.calls[n:]
    assert not any("detalleifialdia" in u or "descargaxbrl" in u for _m, u in new_calls)
    assert len(ci.read_csv(sdir / "documents.csv")) == 4  # sin duplicar filas


def test_detail_400_is_no_detail(tmp_path):
    site = Site(detail_status=400)
    s = ci.download_snapshot(tmp_path, "t", make_client(site), max_issuers=1)
    assert s.no_detail == 4 and s.failed == 0 and s.ok == 0
    docs = ci.read_csv(ci.snapshot_dir(tmp_path, "t") / "documents.csv")
    assert {d["detail_status"] for d in docs} == {"no_detail"}


def test_only_filter(tmp_path):
    site = Site()
    s = ci.download_snapshot(tmp_path, "t", make_client(site), only=["abengoa"])
    assert s.issuers_total == 1


def test_stops_on_anomalous_responses(tmp_path):
    site = Site(xbrl=b"<html>captcha</html>")
    with pytest.raises(RunAborted):
        ci.download_snapshot(
            tmp_path, "t", make_client(site, max_consecutive_errors=2), max_issuers=1
        )


def test_rate_limited_aborts(tmp_path):
    class Limited(Site):
        def __call__(self, method, url, form):
            if "detalleifialdia" in url:
                return res(429, b"", {"Retry-After": "1"})
            return super().__call__(method, url, form)

    with pytest.raises(RunAborted):
        ci.download_snapshot(tmp_path, "t", make_client(Limited(), max_retries=1), max_issuers=1)


def test_expired_form_state_is_renewed_once(tmp_path):
    class Flaky(Site):
        bad = 1

        def __call__(self, method, url, form):
            if method == "POST" and form and form.get("__EVENTTARGET", "").endswith("drpEntidades"):
                if self.bad:
                    self.bad -= 1
                    return res(200, b"<html>sesion caducada</html>")
            return super().__call__(method, url, form)

    s = ci.download_snapshot(tmp_path, "t", make_client(Flaky()), max_issuers=1)
    assert s.failed == 0 and s.periods_listed == 4
    assert list((ci.snapshot_dir(tmp_path, "t") / "anomalies").glob("*.html.gz"))


def test_split_fiscal_year_label():
    page = DETAIL.decode().replace(">2025</span>", ">2025-2026</span>")
    assert cp.parse_detail(page).fiscal_year == 2025


def test_empty_xbrl_body_is_a_definitive_source_defect(tmp_path):
    s = ci.download_snapshot(tmp_path, "t", make_client(Site(xbrl=b"")), max_issuers=1)
    assert s.failed == 0 and s.ok == 0
    docs = ci.read_csv(ci.snapshot_dir(tmp_path, "t") / "documents.csv")
    assert {d["xbrl_status"] for d in docs if d["detail_status"] == "ok"} == {"empty_xbrl"}
