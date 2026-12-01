# ruff: noqa: E501
"""FS-2: contrato e interim de fundamentales (XBRL sintético, sin red ni datos reales)."""

from __future__ import annotations

import csv
import datetime as dt
import gzip
import hashlib
import shutil
from pathlib import Path

import polars as pl
import pytest

from stockpredictor.extraction.manifest import MANIFEST_COLUMNS
from stockpredictor.interim import cnmv_xbrl as xb
from stockpredictor.interim import fundamentals as fu
from stockpredictor.quality import schemas as sc

AS_OF = dt.date(2026, 11, 30)
REAL_REF = Path(__file__).resolve().parents[2] / "data" / "reference"
GE_HREF = "http://www.cnmv.es/xbrl/ipp/ge/2019-01-01/ipp_ge_2019-01-01.xsd"
EN_HREF = "http://www.cnmv.es/xbrl/ipp/en/2019-01-01/ipp_en_2019-01-01.xsd"


def _ctx(cid: str, start: str | None, end: str, member: str) -> str:
    per = (
        f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>"
        if start
        else f"<xbrli:instant>{end}</xbrli:instant>"
    )
    return (
        f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:identifier scheme="x">X</xbrli:identifier>'
        f"</xbrli:entity><xbrli:period>{per}</xbrli:period><xbrli:scenario>"
        f'<xbrldi:explicitMember dimension="d">ipp_ge_dim:{member}</xbrldi:explicitMember>'
        f"</xbrli:scenario></xbrli:context>"
    )


def make_xbrl(
    href: str,
    start: dt.date,
    end: dt.date,
    cur: dict[str, float],
    prior: dict[str, tuple[dt.date, dt.date | None, float]] | None = None,
    unit: str = "euro",
    extra: str = "",
) -> bytes:
    """XBRL mínimo: ``cur`` = hechos del periodo (códigos ``I####``); ``prior`` = comparativos
    ``código -> (inicio, fin o None, valor)``; un saldo se da con inicio = fin del informe."""
    flows = {"I1205", "I1288", "I1265", "I1270", "I1411", "I1435", "I1500", "I0205", "I0300"}
    ctxs = [
        _ctx("flow_cur", start.isoformat(), end.isoformat(), "AcumuladoActualMiembro"),
        _ctx("inst_cur", None, end.isoformat(), "PeriodoActualMiembro"),
        _ctx("pct", start.isoformat(), end.isoformat(), "PorcentajeMiembro"),
    ]
    facts = []
    for code, v in cur.items():
        ref = "flow_cur" if code in flows else "inst_cur"
        facts.append(f'<ipp_ge:{code} contextRef="{ref}" unitRef="{unit}">{v}</ipp_ge:{code}>')
    for i, (code, (ps, pe, v)) in enumerate((prior or {}).items()):
        cid = f"prior{i}"
        ctxs.append(
            _ctx(
                cid,
                None if pe is None else ps.isoformat(),
                (pe or ps).isoformat(),
                "PeriodoAnteriorMiembro",
            )
        )
        facts.append(f'<ipp_ge:{code} contextRef="{cid}" unitRef="{unit}">{v}</ipp_ge:{code}>')
    body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
        'xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:ipp_ge="urn:x">'
        f'<link:schemaRef xlink:type="simple" xlink:href="{href}"/>'
        + "".join(ctxs)
        + f'<xbrli:unit id="{unit}"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>'
        + "".join(facts)
        + extra
        + "</xbrli:xbrl>"
    )
    return body.encode()


def _ge_values(assets: float, equity: float, revenue: float, ni: float, scale: float = 1.0) -> dict:
    return {
        "I1100": assets * scale,
        "I1200": assets * scale,
        "I1195": equity * scale,
        "I1116": 100.0 * scale,
        "I1123": 50.0 * scale,
        "I1205": revenue * scale,
        "I1288": ni * scale,
        "I1265": ni * 1.25 * scale,
        "I1270": -ni * 0.25 * scale,
        "I1411": 10.0 * scale,
        "I1435": 90.0 * scale,
        "I1500": 40.0 * scale,
    }


def _en_values(assets: float, equity: float, ni: float) -> dict:
    return {"I1150": assets, "I1460": assets, "I1450": equity, "I1570": ni}


class Raw:
    """Instantánea sintética de ``raw/fundamentals/cnmv/<snapshot>`` y tablas de referencia."""

    def __init__(self, tmp: Path):
        self.raw = tmp / "raw"
        self.ref = tmp / "ref"
        self.snap = self.raw / "fundamentals" / "cnmv" / "snap"
        (self.snap / "xbrl").mkdir(parents=True)
        self.ref.mkdir()
        self.issuers: list[tuple[str, str, str]] = []
        self.docs: list[dict[str, str]] = []
        self.manifest: list[dict[str, str]] = []
        shutil.copy(REAL_REF / fu.CONCEPT_MAP_FILE, self.ref / fu.CONCEPT_MAP_FILE)
        self.issuer_map: list[tuple[str, str]] = []
        self.financial: list[str] = []

    def add_issuer(self, code: str, typ: str, company: str | None, financial: bool = False) -> None:
        self.issuers.append((code, code.split()[0], typ))
        if company:
            self.issuer_map.append((company, code))
        if financial and company:
            self.financial.append(company)

    def add_doc(
        self,
        nreg: str,
        code: str,
        start: dt.date,
        end: dt.date,
        published: dt.date | None,
        xml: bytes | None,
        semester: int,
    ) -> None:
        self.docs.append(
            {
                "nreg": nreg, "issuer_code": code, "issuer_cif": code.split()[0],
                "period_label": "x", "period_start": start.isoformat(), "period_end": end.isoformat(),
                "semester": str(semester), "fiscal_year": str(end.year),
                "published_at": published.isoformat() if published else "", "xbrl_guid": "",
                "has_pdf": "True", "detail_status": "ok", "xbrl_status": "ok" if xml else "no_detail",
            }
        )  # fmt: skip
        if xml:
            raw = gzip.compress(xml, mtime=0)
            rel = f"xbrl/{nreg}.xml.gz"
            (self.snap / rel).write_bytes(raw)
            row = dict.fromkeys(MANIFEST_COLUMNS, "")
            row.update(
                ticker=f"xbrl:{nreg}", status="ok", file=rel, sha256=hashlib.sha256(raw).hexdigest()
            )
            self.manifest.append(row)

    def write(self) -> None:
        with (self.snap / "issuers.csv").open("w", newline="", encoding="utf8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["code", "cif", "issuer_type", "name"])
            for code, cif, typ in self.issuers:
                w.writerow([code, cif, typ, code])
        with (self.snap / "documents.csv").open("w", newline="", encoding="utf8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(self.docs[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(self.docs)
        with (self.snap / "manifest.csv").open("w", newline="", encoding="utf8") as fh:
            w = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(self.manifest)
        with (self.ref / fu.ISSUERS_FILE).open("w", newline="", encoding="utf8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["company_id", "issuer_code"])
            w.writerows(self.issuer_map)
        with (self.ref / fu.FINANCIAL_FILE).open("w", newline="", encoding="utf8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["company_id"])
            for c in self.financial:
                w.writerow([c])

    def build(self, out: Path, **kw):
        self.write()
        return fu.build_interim_fundamentals(
            self.raw, out, "snap", params=fu.FundamentalsParams(), reference_dir=self.ref,
            as_of=AS_OF, workers=1, **kw,
        )  # fmt: skip


@pytest.fixture
def raw(tmp_path: Path) -> Raw:
    r = Raw(tmp_path)
    r.add_issuer("A1 #GE", "GE", "es_acme")
    r.add_issuer("B1 #EN", "EN", "es_banco", financial=True)
    # H1 2020 (publicado 2020-08-20) y año 2020 (2021-02-26); el año trae el comparativo de H1 con
    # ingresos reexpresados y el saldo del cierre anterior sin cambios.
    h1 = make_xbrl(
        GE_HREF, dt.date(2020, 1, 1), dt.date(2020, 6, 30), _ge_values(1000, 400, 500, 80)
    )
    fy = make_xbrl(
        GE_HREF,
        dt.date(2020, 1, 1),
        dt.date(2020, 12, 31),
        _ge_values(1100, 450, 1050, 160),
        prior={
            "I1205": (
                dt.date(2020, 1, 1),
                dt.date(2020, 6, 30),
                400.0,
            ),  # H1 reexpresado: 500 -> 400
            "I1288": (dt.date(2020, 1, 1), dt.date(2020, 6, 30), 80.0),  # sin cambio
        },
        extra="",
    )
    r.add_doc("1", "A1 #GE", dt.date(2020, 1, 1), dt.date(2020, 6, 30), dt.date(2020, 8, 20), h1, 1)
    r.add_doc(
        "2", "A1 #GE", dt.date(2020, 1, 1), dt.date(2020, 12, 31), dt.date(2021, 2, 26), fy, 2
    )
    bank = make_xbrl(EN_HREF, dt.date(2020, 1, 1), dt.date(2020, 12, 31), _en_values(9000, 700, 90))
    r.add_doc(
        "3", "B1 #EN", dt.date(2020, 1, 1), dt.date(2020, 12, 31), dt.date(2021, 3, 1), bank, 2
    )
    return r


# --- Lectura de hechos ---------------------------------------------------------------------------


def test_parse_facts_filters_period_and_dimensions() -> None:
    data = make_xbrl(
        GE_HREF, dt.date(2020, 1, 1), dt.date(2020, 6, 30), {"I1205": 5.0, "I1100": 7.0}
    )
    parsed = xb.parse_facts(data)
    assert {f.concept for f in parsed.facts} == {"I1205", "I1100"}
    assert parsed.schema_refs == (GE_HREF,)
    ps, pe = dt.date(2020, 1, 1), dt.date(2020, 6, 30)
    assert all(xb.is_period_fact(f, ps, pe) for f in parsed.facts)
    # Otro periodo y otra dimensión (porcentaje) no son del informe.
    other = xb.Fact("I1205", xb.Context(ps, dt.date(2019, 6, 30), "", ()), "euro", 1.0)
    pct = xb.Fact("I1205", xb.Context(ps, pe, "", ("PorcentajeMiembro",)), "euro", 12.0)
    assert not xb.is_period_fact(other, ps, pe)
    assert not xb.is_period_fact(pct, ps, pe)


def test_parse_facts_rejects_non_xml() -> None:
    with pytest.raises(xb.XbrlError):
        xb.parse_facts(b"<html")
    with pytest.raises(xb.XbrlError):
        xb.parse_facts(b"no es xml")


# --- Mapa de conceptos ----------------------------------------------------------------------------


def test_concept_map_is_consistent() -> None:
    cmap = fu.load_concept_map(REAL_REF)
    assert len(cmap) == 9  # 3 tipos x (2008, 2016, 2019)
    for tax, by_scope in cmap.items():
        assert set(by_scope) == {"consolidated", "individual"}, tax
        for scope, fields in by_scope.items():
            for needed in ("total_assets", "equity", "net_income"):
                assert needed in fields, (tax, scope, needed)
            for field, rules in fields.items():
                assert field in sc.FUNDAMENTAL_CONCEPTS
                assert len({r.concept for r in rules}) == len(rules), (tax, scope, field)
    # Las familias de banca y seguros no mapean ingresos ni deuda (no aplican).
    for tax in cmap:
        if "_en_" in tax or "enc" in tax or "_se_" in tax or "seg" in tax:
            assert not {"revenue", "financial_debt"} & set(cmap[tax]["consolidated"]), tax


def test_old_depreciation_uses_absolute_value() -> None:
    rules = fu.load_concept_map(REAL_REF)["ipp-gen-2008-01-01"]["consolidated"][
        "depreciation_amortization"
    ]
    assert [r.sign for r in rules] == [0]


# --- Versiones y tolerancias ----------------------------------------------------------------------


def test_differs_ignores_rounding_but_not_restatements() -> None:
    p = fu.FundamentalsParams()
    assert not fu.differs(12_345_678_000.0, 12_346_000_000.0, p)  # redondeo a millones
    assert not fu.differs(1_000_000.0, 1_000_400.0, p)  # 0,04 %
    assert fu.differs(500_000_000.0, 450_000_000.0, p)  # reexpresión real
    assert fu.differs(0.0, 5_000_000.0, p)


# --- Contrato -------------------------------------------------------------------------------------


def _row(**kw) -> dict:
    base = {
        "company_id": "es_acme", "issuer_code": "A1", "scope": "consolidated",
        "period_start": dt.date(2020, 1, 1), "period_end": dt.date(2020, 6, 30),
        "period_type": "half_year", "fiscal_year": 2020, "concept": "revenue", "version": 0,
        "value": 5.0, "value_status": "ok", "currency": "EUR",
        "available_at": dt.date(2020, 8, 20), "available_at_estimated": False,
        "available_at_source": "cnmv_detail", "source_filing_id": "1", "taxonomy": "t",
        "is_restated": False, "first_release_value": 5.0, "is_test_data": False,
    }  # fmt: skip
    base.update(kw)
    return base


def _frame(*rows: dict) -> pl.DataFrame:
    return pl.DataFrame(list(rows), schema=sc.FUNDAMENTALS_COLUMNS)


def test_contract_accepts_valid_rows() -> None:
    res = sc.validate_fundamentals_reported(_frame(_row()), AS_OF)
    assert res.n_rows == 1


def test_contract_rejects_missing_available_at_in_real_data() -> None:
    """Regla 9: un dato real sin fecha de disponibilidad no entra."""
    with pytest.raises(sc.DataContractError):
        sc.validate_fundamentals_reported(_frame(_row(available_at=None)), AS_OF)


@pytest.mark.parametrize(
    "bad",
    [
        {"available_at": dt.date(2020, 6, 29)},  # antes del cierre
        {"available_at": dt.date(2030, 1, 1)},  # futuro
        {"value": None},  # estado ok sin valor
        {"value_status": "not_reported"},  # valor con estado distinto de ok
        {"value": float("inf")},
        {"concept": "ebitda"},
        {"scope": "group"},
        {"available_at_estimated": True},  # bandera sin fuente estimada
        {"available_at_source": "invented_test"},  # fecha inventada en dato real
        {"is_test_data": True},  # dato de prueba sin fecha inventada
        {"version": 1},  # is_restated no coincide
        {"version": 1, "is_restated": True, "value_status": "not_reported", "value": None},
    ],
)
def test_contract_rejects_invalid_rows(bad: dict) -> None:
    with pytest.raises(sc.DataContractError):
        sc.validate_fundamentals_reported(_frame(_row(**bad)), AS_OF)


def test_contract_accepts_invented_date_only_as_test_data() -> None:
    row = _row(available_at_source="invented_test", is_test_data=True, available_at_estimated=False)
    sc.validate_fundamentals_reported(_frame(row), AS_OF)


def test_contract_rejects_duplicate_keys() -> None:
    with pytest.raises(sc.DataContractError):
        sc.validate_fundamentals_reported(_frame(_row(), _row()), AS_OF)


# --- Interim de extremo a extremo -----------------------------------------------------------------


def _read(out: Path, name: str) -> pl.DataFrame:
    return pl.read_parquet(out / name)


def test_build_end_to_end(raw: Raw, tmp_path: Path) -> None:
    out = raw.build(tmp_path / "out")
    rep = _read(out, fu.FUNDAMENTALS_FILE)
    fil = _read(out, fu.FILINGS_FILE)
    assert fil["parse_status"].to_list() == ["ok", "ok", "ok"]
    assert not fil["available_at_estimated"].any()

    def cell(company: str, scope: str, end: dt.date, concept: str) -> pl.DataFrame:
        return rep.filter(
            (pl.col("company_id") == company)
            & (pl.col("scope") == scope)
            & (pl.col("period_end") == end)
            & (pl.col("concept") == concept)
        ).sort("version")

    # Valores propios, con signo canónico: el impuesto es gasto positivo, la deuda suma dos partidas.
    fy_end = dt.date(2020, 12, 31)
    assert cell("es_acme", "consolidated", fy_end, "revenue")["value"].to_list() == [1050.0]
    assert cell("es_acme", "consolidated", fy_end, "income_tax_expense")["value"].to_list() == [
        40.0
    ]
    assert cell("es_acme", "consolidated", fy_end, "financial_debt")["value"].to_list() == [150.0]
    # El porcentaje (dimensión distinta) y el ámbito individual vacío no producen filas.
    assert set(rep.filter(pl.col("company_id") == "es_acme")["scope"]) == {"consolidated"}
    # Reexpresión: H1 ingresos 500 (agosto 2020) -> 400 (febrero 2021); net_income no cambia.
    rev = cell("es_acme", "consolidated", dt.date(2020, 6, 30), "revenue")
    assert rev["value"].to_list() == [500.0, 400.0]
    assert rev["available_at"].to_list() == [dt.date(2020, 8, 20), dt.date(2021, 2, 26)]
    assert rev["is_restated"].to_list() == [False, True]
    assert rev["first_release_value"].to_list() == [500.0, 500.0]
    assert rev["source_filing_id"].to_list() == ["1", "2"]
    assert cell("es_acme", "consolidated", dt.date(2020, 6, 30), "net_income").height == 1
    # Saldo comparativo ausente en este informe: no se inventa ninguna versión.
    assert cell("es_acme", "consolidated", dt.date(2020, 6, 30), "total_assets").height == 1


def test_financial_entity_statuses(raw: Raw, tmp_path: Path) -> None:
    out = raw.build(tmp_path / "out")
    rep = _read(out, fu.FUNDAMENTALS_FILE).filter(pl.col("company_id") == "es_banco")
    status = dict(
        rep.filter(pl.col("scope") == "consolidated").select("concept", "value_status").iter_rows()
    )
    for c in (
        "revenue",
        "financial_debt",
        "operating_cash_flow",
        "depreciation_amortization",
        "cash",
    ):
        assert status[c] == "not_applicable", c
    assert status["net_income"] == "ok" and status["equity"] == "ok"
    assert (
        status["income_tax_expense"] == "not_reported"
    )  # la taxonomía lo trae pero este informe no
    assert (
        rep.filter(pl.col("value_status") != "ok")["value"].null_count()
        == rep.filter(pl.col("value_status") != "ok").height
    )


def test_estimated_available_at_when_publication_missing_or_before_close(
    raw: Raw, tmp_path: Path
) -> None:
    raw.add_doc(
        "4", "A1 #GE", dt.date(2021, 1, 1), dt.date(2021, 6, 30), None,
        make_xbrl(GE_HREF, dt.date(2021, 1, 1), dt.date(2021, 6, 30), _ge_values(1200, 500, 600, 90)),
        1,
    )  # fmt: skip
    raw.add_doc(
        "5", "A1 #GE", dt.date(2021, 7, 1), dt.date(2021, 12, 31), dt.date(2021, 12, 1),
        make_xbrl(GE_HREF, dt.date(2021, 7, 1), dt.date(2021, 12, 31), _ge_values(1300, 520, 80, 10)),
        2,
    )  # fmt: skip
    out = raw.build(tmp_path / "out")
    fil = _read(out, fu.FILINGS_FILE).filter(pl.col("source_filing_id").is_in(["4", "5"]))
    assert fil["available_at_estimated"].all()
    assert set(fil["available_at_source"]) == {"estimated_conservative"}
    by = {r["source_filing_id"]: r["available_at"] for r in fil.iter_rows(named=True)}
    assert by["4"] == dt.date(2021, 6, 30) + dt.timedelta(days=122)
    assert by["5"] == dt.date(2021, 12, 31) + dt.timedelta(days=122)
    rep = _read(out, fu.FUNDAMENTALS_FILE).filter(pl.col("source_filing_id") == "4")
    assert rep["available_at_estimated"].all()
    assert rep["available_at"].min() >= dt.date(2021, 6, 30)


def test_build_is_reproducible_by_hash_and_bytes(raw: Raw, tmp_path: Path) -> None:
    a = raw.build(tmp_path / "a")
    b = raw.build(tmp_path / "b")
    assert a.name == b.name
    for f in (fu.FUNDAMENTALS_FILE, fu.FILINGS_FILE):
        assert (a / f).read_bytes() == (b / f).read_bytes()


def test_hash_changes_when_inputs_change(raw: Raw, tmp_path: Path) -> None:
    a = raw.build(tmp_path / "a")
    raw.add_doc(
        "9", "A1 #GE", dt.date(2021, 1, 1), dt.date(2021, 6, 30), dt.date(2021, 8, 1),
        make_xbrl(GE_HREF, dt.date(2021, 1, 1), dt.date(2021, 6, 30), _ge_values(1, 1, 1, 1)), 1,
    )  # fmt: skip
    b = raw.build(tmp_path / "b")
    assert a.name != b.name


def test_tampered_xbrl_is_an_extraction_error_not_data(raw: Raw, tmp_path: Path) -> None:
    raw.write()
    (raw.snap / "xbrl" / "1.xml.gz").write_bytes(b"alterado")
    out = fu.build_interim_fundamentals(
        raw.raw, tmp_path / "o", "snap", params=fu.FundamentalsParams(), reference_dir=raw.ref,
        as_of=AS_OF, workers=1,
    )  # fmt: skip
    fil = _read(out, fu.FILINGS_FILE).filter(pl.col("source_filing_id") == "1")
    assert fil["parse_status"].to_list() == ["extraction_error"]
    assert "sha256" in fil["parse_error"][0]
    rep = _read(out, fu.FUNDAMENTALS_FILE)
    assert rep.filter((pl.col("source_filing_id") == "1") & ~pl.col("is_restated")).height == 0


def test_filing_without_xbrl_is_listed_but_has_no_values(raw: Raw, tmp_path: Path) -> None:
    raw.add_doc("7", "A1 #GE", dt.date(2007, 1, 1), dt.date(2007, 6, 30), None, None, 1)
    out = raw.build(tmp_path / "out")
    fil = _read(out, fu.FILINGS_FILE).filter(pl.col("source_filing_id") == "7")
    assert fil["parse_status"].to_list() == ["no_xbrl"]
    assert _read(out, fu.FUNDAMENTALS_FILE).filter(pl.col("source_filing_id") == "7").is_empty()


def test_unmapped_issuer_is_left_out_and_counted(raw: Raw, tmp_path: Path) -> None:
    raw.add_issuer("Z9 #GE", "GE", None)
    raw.add_doc(
        "8", "Z9 #GE", dt.date(2020, 1, 1), dt.date(2020, 6, 30), dt.date(2020, 8, 1),
        make_xbrl(GE_HREF, dt.date(2020, 1, 1), dt.date(2020, 6, 30), _ge_values(1, 1, 1, 1)), 1,
    )  # fmt: skip
    out = raw.build(tmp_path / "out")
    assert "8" not in set(_read(out, fu.FILINGS_FILE)["source_filing_id"])
    import json

    summary = json.loads((out / fu.MANIFEST_FILE).read_text(encoding="utf8"))["summary"]
    assert summary["raw"]["unmapped_issuer"] == 1


def test_bank_issuer_not_listed_as_financial_fails(raw: Raw, tmp_path: Path) -> None:
    raw.financial.clear()
    raw.write()
    with pytest.raises(fu.FundamentalsError, match="financial_entities"):
        fu.build_interim_fundamentals(
            raw.raw, tmp_path / "o", "snap", params=fu.FundamentalsParams(),
            reference_dir=raw.ref, as_of=AS_OF, workers=1,
        )  # fmt: skip


def test_unknown_unit_is_extraction_error(raw: Raw, tmp_path: Path) -> None:
    raw.add_doc(
        "6", "A1 #GE", dt.date(2021, 1, 1), dt.date(2021, 6, 30), dt.date(2021, 8, 1),
        make_xbrl(
            GE_HREF, dt.date(2021, 1, 1), dt.date(2021, 6, 30), _ge_values(5, 5, 5, 5), unit="dolar"
        ),
        1,
    )  # fmt: skip
    out = raw.build(tmp_path / "out")
    rep = _read(out, fu.FUNDAMENTALS_FILE).filter(
        (pl.col("source_filing_id") == "6") & (pl.col("concept") == "revenue")
    )
    assert rep["value_status"].to_list() == ["extraction_error"]
    assert rep["value"].null_count() == 1


def test_overlapping_issuers_same_period_keep_one(raw: Raw, tmp_path: Path) -> None:
    raw.add_issuer("A2 #GE", "GE", "es_acme")  # emisor sucesor de la misma empresa
    raw.add_doc(
        "10", "A2 #GE", dt.date(2020, 1, 1), dt.date(2020, 6, 30), dt.date(2020, 9, 1),
        make_xbrl(GE_HREF, dt.date(2020, 1, 1), dt.date(2020, 6, 30), _ge_values(1, 1, 1, 1)), 1,
    )  # fmt: skip
    out = raw.build(tmp_path / "out")
    fil = _read(out, fu.FILINGS_FILE)
    assert fil.filter(pl.col("source_filing_id") == "10")["superseded_by"].to_list() == ["1"]
    rep = _read(out, fu.FUNDAMENTALS_FILE)
    assert rep.filter(pl.col("source_filing_id") == "10").is_empty()


def test_conservative_delay_takes_the_larger_of_fallback_and_observed() -> None:
    def doc(i: int, delay: int) -> fu.RawDoc:
        end = dt.date(2015, 6, 30)
        return fu.RawDoc(
            str(i), "A", "GE", "c", dt.date(2015, 1, 1), end, 1, 2015,
            end + dt.timedelta(days=delay), "ok", "f", "h",
        )  # fmt: skip

    late = dt.date(2026, 1, 1)
    anchor = fu.RawDoc(
        "z", "A", "GE", "c", dt.date(2025, 7, 1), dt.date(2025, 12, 31), 2, 2025, late, "ok", "f", "h"
    )  # fmt: skip
    params = fu.FundamentalsParams()
    d, info = fu.conservative_delay_days([doc(i, 60) for i in range(20)] + [anchor], params)
    assert d == 122 and info["percentile_observed_days"] == 60
    d2, _ = fu.conservative_delay_days([doc(i, 200) for i in range(20)] + [anchor], params)
    assert d2 == 200
