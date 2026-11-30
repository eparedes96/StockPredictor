# Calidad del interim de fundamentales `d0d097356a3d678f`

Versión de código `fs2.1`, contrato `1`. Cifras medidas sobre la instantánea indicada en el manifiesto.

## Informes (filings)

- Documentos leídos del raw: 2030 (sin `company_id`: 27; sin periodo: 273).
- Informes en la tabla: 1730 (3 desplazados por otro emisor de la misma empresa y periodo).
- Estado de lectura: {'ok': 1727}.
- Con `available_at` estimado (publicación ausente o anterior al cierre): 2.
- Retraso de publicación observado (informes con fecha real, n = 1725): p5 24.0, mediana 47.0, p95 60.0 días. Retraso conservador aplicado: **122 días** ({'fallback_days': 122, 'n_observed': 1465, 'cutoff': '2023-11-06', 'percentile_observed_days': 60}).
- Taxonomías leídas: {'ipp-enc-2008-01-01': 118, 'ipp-gen-2008-01-01': 610, 'ipp-seg-2008-01-01': 16, 'ipp_en_2016-06-01': 39, 'ipp_en_2019-01-01': 101, 'ipp_ge_2016-06-01': 207, 'ipp_ge_2019-01-01': 615, 'ipp_se_2016-06-01': 5, 'ipp_se_2019-01-01': 16}.

## Valores

- Filas: 40213 (37946 primeras versiones; 2267 versiones posteriores por reexpresión en 562 informes).
- Reexpresiones por concepto: {'cash': 108, 'depreciation_amortization': 216, 'equity': 122, 'financial_debt': 137, 'income_tax_expense': 325, 'net_income': 188, 'operating_cash_flow': 238, 'pre_tax_income': 372, 'revenue': 297, 'total_assets': 132, 'total_liabilities_equity': 132}.
- Identidad contable (activo = pasivo + patrimonio, tolerancia 0.5%): 0 de 3449 no cuadran.
- Informes con activo por ámbito: {'consolidated': 1723, 'individual': 1726}.

| concepto | estado | n (primera versión) |
|---|---|---|
| cash | not_applicable | 600 |
| cash | not_reported | 94 |
| cash | ok | 2756 |
| depreciation_amortization | extraction_error | 152 |
| depreciation_amortization | not_applicable | 600 |
| depreciation_amortization | not_reported | 137 |
| depreciation_amortization | ok | 2561 |
| equity | ok | 3449 |
| financial_debt | not_applicable | 600 |
| financial_debt | not_reported | 85 |
| financial_debt | ok | 2764 |
| income_tax_expense | not_reported | 361 |
| income_tax_expense | ok | 3089 |
| net_income | not_reported | 28 |
| net_income | ok | 3422 |
| operating_cash_flow | not_applicable | 600 |
| operating_cash_flow | not_reported | 94 |
| operating_cash_flow | ok | 2756 |
| pre_tax_income | not_reported | 28 |
| pre_tax_income | ok | 3422 |
| revenue | not_applicable | 600 |
| revenue | not_reported | 47 |
| revenue | ok | 2803 |
| total_assets | ok | 3449 |
| total_liabilities_equity | ok | 3449 |

## Avisos de contrato (no bloquean)

| check | columna | casos |
|---|---|---|
| assets_and_cash_non_negative | fundamentals_warnings | 2 |
| depreciation_non_negative | fundamentals_warnings | 4 |
