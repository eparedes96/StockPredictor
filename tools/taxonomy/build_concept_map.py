# ruff: noqa: E501
"""Genera ``data/reference/taxonomy_concept_map.csv`` (FS-2, ADR 0055).

Cada fila liga un concepto de las taxonomías del IPP de la CNMV con un campo canónico del interim de
fundamentales. Los códigos ``I####`` de 2016 y 2019 se verificaron contra las etiquetas oficiales
(``*-label.xml`` de ``cnmv.es/xbrl/ipp/<tipo>/<fecha>/``, descargadas el 2026-11-30); los nombres de la
taxonomía de 2008 (sin etiquetas descargables) se verificaron contra valores reales: totales que cuadran
(activo = pasivo + patrimonio) y presencia del concepto en las muestras de cada tipo de emisor.

Uso: ``python tools/taxonomy/build_concept_map.py`` (sin red ni dependencias fuera de la stdlib).
"""

from __future__ import annotations

import csv
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "data" / "reference" / "taxonomy_concept_map.csv"
SOURCE_DATE = "2026-11-30"
HEADER = [
    "taxonomy",
    "epoch_from",
    "epoch_to",
    "issuer_type",
    "scope",
    "source_concept",
    "canonical_field",
    "sign",
    "source",
    "source_ref",
    "notes",
]
LABEL_URL = "http://www.cnmv.es/xbrl/ipp/{t}/{d}/ipp_{t}_{d}-label.xml"

# Familias 2016/2019: (campo, código consolidado, código individual, signo, nota).
GE_NEW = [
    ("revenue", "I1205", "I0205", 1, "(+) Importe neto de la cifra de negocios"),
    (
        "net_income",
        "I1288",
        "I0300",
        1,
        "Resultado consolidado del periodo / resultado del periodo",
    ),
    ("pre_tax_income", "I1265", "I0265", 1, "= Resultado antes de impuestos"),
    (
        "income_tax_expense",
        "I1270",
        "I0270",
        -1,
        "(+/-) Impuesto sobre beneficios; el gasto viene en negativo",
    ),
    (
        "depreciation_amortization",
        "I1411",
        "I0411",
        1,
        "(+) Amortización del inmovilizado (flujo de explotación)",
    ),
    (
        "operating_cash_flow",
        "I1435",
        "I0435",
        1,
        "A) Flujos de efectivo de las actividades de explotación",
    ),
    (
        "cash",
        "I1500",
        "I0500",
        1,
        "G) Efectivo y equivalentes al final del periodo (estado de flujos)",
    ),
    ("total_assets", "I1100", "I0100", 1, "TOTAL ACTIVO (A + B)"),
    ("equity", "I1195", "I0195", 1, "A) PATRIMONIO NETO (A.1 + A.2 + A.3), con minoritarios"),
    ("total_liabilities_equity", "I1200", "I0200", 1, "TOTAL PASIVO Y PATRIMONIO NETO"),
    (
        "financial_debt",
        "I1116",
        "I0116",
        1,
        "Pasivos financieros no corrientes / Deudas a largo plazo",
    ),
    (
        "financial_debt",
        "I1123",
        "I0123",
        1,
        "Pasivos financieros corrientes / Deudas a corto plazo",
    ),
]
EN_NEW = [
    ("net_income", "I1570", "I0570", 1, "= RESULTADO DEL PERIODO"),
    (
        "pre_tax_income",
        "I1550",
        "I0550",
        1,
        "Ganancias o pérdidas antes de impuestos de actividades continuadas",
    ),
    (
        "income_tax_expense",
        "I1551",
        "I0551",
        -1,
        "(+/-) Gastos o ingresos por impuestos sobre las ganancias",
    ),
    ("total_assets", "I1150", "I0150", 1, "TOTAL ACTIVO"),
    ("equity", "I1450", "I0450", 1, "TOTAL PATRIMONIO NETO"),
    ("total_liabilities_equity", "I1460", "I0460", 1, "TOTAL PATRIMONIO NETO Y PASIVO"),
]
SE_NEW = [
    (
        "net_income",
        "I1288",
        "I0300",
        1,
        "G) Resultado consolidado del periodo / resultado del periodo",
    ),
    ("pre_tax_income", "I1265", "I0265", 1, "E) RESULTADO ANTES DE IMPUESTOS"),
    ("income_tax_expense", "I1270", "I0270", -1, "(+/-) Impuesto sobre beneficios"),
    ("total_assets", "I1100", "I0100", 1, "TOTAL ACTIVO"),
    ("equity", "I1195", "I0195", 1, "TOTAL PATRIMONIO NETO"),
    ("total_liabilities_equity", "I1200", "I0200", 1, "TOTAL PATRIMONIO NETO Y PASIVO"),
]
# Taxonomía de 2008: (campo, concepto consolidado, concepto individual, signo). Signo 0 = valor absoluto:
# el concepto sale dos veces (cuenta de resultados en negativo y flujo de efectivo en positivo).
GE_OLD = [
    ("revenue", "RevenueTotalByNature", "RevenueTotalByNature", 1),
    ("net_income", "ResultadoEjercicioNiif", "ResultadoEjercicioNacional", 1),
    ("pre_tax_income", "ResultadoAntesImpuestosNiif", "ResultadoAntesImpuestosNacional", 1),
    ("income_tax_expense", "IncomeTaxExpenseIncome", "IncomeTaxExpenseIncome", -1),
    ("depreciation_amortization", "DepreciationAndAmortisation", "DepreciationAndAmortisation", 0),
    (
        "operating_cash_flow",
        "FlujosEfectivoActividadesExplotacionIndirectoNiif",
        "FlujosEfectivoActividadesExplotacionNacional",
        1,
    ),
    (
        "cash",
        "EfectivoEquivalentesEfectivoFinalEjercicioIndirectoNiif",
        "EfectivoEquivalentesEfectivoFinalEjercicioNacional",
        1,
    ),
    ("total_assets", "TotalActivoNiif", "TotalActivoNacional", 1),
    ("equity", "PatrimonioNetoNiif", "PatrimonioNetoNacional", 1),
    (
        "total_liabilities_equity",
        "TotalPasivoPatrimonioNetoNiif",
        "TotalPatrimonioNetoPasivoNacional",
        1,
    ),
    ("financial_debt", "DeudasLargoPlazo", "DeudasLargoPlazo", 1),
    ("financial_debt", "DeudasCortoPlazo", "DeudasCortoPlazo", 1),
]
# Sin impuesto sobre beneficios: ``ImpuestoSobreBeneficios`` no cuadra con resultado antes de impuestos
# menos resultado neto en bancos ni aseguradoras de 2008 (11 de 235 informes), así que no se mapea.
EN_OLD = [
    ("net_income", "ResultadoConsolidadoEjercicioNiif", "ResultadoEjercicioNacional", 1),
    ("pre_tax_income", "ResultadoAntesImpuestosNiif", "ResultadoAntesImpuestosNacional", 1),
    ("total_assets", "TotalActivoNiif", "TotalActivoNacional", 1),
    ("equity", "TotalPatrimonioNetoNiif", "TotalPatrimonioNetoNacional", 1),
    (
        "total_liabilities_equity",
        "TotalPatrimonioNetoPasivoNiif",
        "TotalPatrimonioNetoPasivoNacional",
        1,
    ),
]
SE_OLD = [
    ("net_income", "ResultadoEjercicioNiif", "ResultadoEjercicioNacional", 1),
    ("pre_tax_income", "ProfitLossBeforeTax", "ProfitLossBeforeTax", 1),
    ("total_assets", "TotalActivoNiif", "TotalActivoNacional", 1),
    ("equity", "TotalPatrimonioNetoNiif", "TotalPatrimonioNetoNacional", 1),
    (
        "total_liabilities_equity",
        "TotalPatrimonioNetoPasivoNiif",
        "TotalPatrimonioNetoPasivoNacional",
        1,
    ),
]


def rows() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []

    def add(tax, a, b, typ, scope, concept, field, sign, ref, notes):
        out.append(
            {
                "taxonomy": tax,
                "epoch_from": a,
                "epoch_to": b,
                "issuer_type": typ,
                "scope": scope,
                "source_concept": concept,
                "canonical_field": field,
                "sign": str(sign),
                "source": "cnmv_taxonomy_label_linkbase"
                if concept.startswith("I")
                else "cnmv_taxonomy_instance_names",
                "source_ref": ref,
                "notes": notes,
            }
        )

    for typ, table in (("ge", GE_NEW), ("en", EN_NEW), ("se", SE_NEW)):
        for d, a, b in (
            ("2016-06-01", "2016-06-01", "2018-12-31"),
            ("2019-01-01", "2019-01-01", ""),
        ):
            tax = f"ipp_{typ}_{d}"
            ref = LABEL_URL.format(t=typ, d=d)
            for field, cons, ind, sign, note in table:
                add(tax, a, b, typ.upper(), "consolidated", cons, field, sign, ref, note)
                add(tax, a, b, typ.upper(), "individual", ind, field, sign, ref, note)
    for typ, name, table in (
        ("GE", "ipp-gen-2008-01-01", GE_OLD),
        ("EN", "ipp-enc-2008-01-01", EN_OLD),
        ("SE", "ipp-seg-2008-01-01", SE_OLD),
    ):
        for field, cons, ind, sign in table:
            ref = "instancias reales (ver docs/decisiones/0055)"
            add(name, "2008-01-01", "2015-12-31", typ, "consolidated", cons, field, sign, ref, "")
            add(name, "2008-01-01", "2015-12-31", typ, "individual", ind, field, sign, ref, "")
    for r in out:
        r["source_date"] = SOURCE_DATE
    return out


def main() -> None:
    data = rows()
    header = [*HEADER[:-1], "source_date", HEADER[-1]]
    with OUT.open("w", newline="", encoding="utf8") as fh:
        w = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        w.writeheader()
        for r in data:
            w.writerow({k: r.get(k, "") for k in header})
    print(f"{len(data)} filas en {OUT}")


if __name__ == "__main__":
    main()
