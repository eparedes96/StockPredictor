# Calidad del interim de fundamentales `e355915005744793`

Versión de código `fs2.1`, contrato `1`. Cifras medidas sobre la instantánea indicada en el manifiesto.

## Informes (filings)

- Documentos leídos del raw: 2030 (sin `company_id`: 9; sin periodo: 273).
- Informes en la tabla: 1748 (3 desplazados por otro emisor de la misma empresa y periodo).
- Estado de lectura: {'ok': 1745}.
- Con `available_at` estimado (publicación ausente o anterior al cierre): 2.
- Retraso de publicación observado (informes con fecha real, n = 1743): p5 24.0, mediana 48.0, p95 60.0 días. Retraso conservador aplicado: **122 días** ({'fallback_days': 122, 'n_observed': 1478, 'cutoff': '2023-11-19', 'percentile_observed_days': 61}).
- Taxonomías leídas: {'ipp-enc-2008-01-01': 118, 'ipp-gen-2008-01-01': 610, 'ipp-seg-2008-01-01': 16, 'ipp_en_2016-06-01': 39, 'ipp_en_2019-01-01': 101, 'ipp_ge_2016-06-01': 209, 'ipp_ge_2019-01-01': 631, 'ipp_se_2016-06-01': 5, 'ipp_se_2019-01-01': 16}.

## Valores

- Filas: 40644 (38342 primeras versiones; 2302 versiones posteriores por reexpresión en 568 informes).
- Reexpresiones por concepto: {'cash': 110, 'depreciation_amortization': 218, 'equity': 126, 'financial_debt': 143, 'income_tax_expense': 327, 'net_income': 190, 'operating_cash_flow': 242, 'pre_tax_income': 375, 'revenue': 299, 'total_assets': 136, 'total_liabilities_equity': 136}.
- Identidad contable (activo = pasivo + patrimonio, tolerancia 0.5%): 0 de 3485 no cuadran.
- Informes con activo por ámbito: {'consolidated': 1741, 'individual': 1744}.

| concepto | estado | n (primera versión) |
|---|---|---|
| cash | not_applicable | 600 |
| cash | not_reported | 94 |
| cash | ok | 2792 |
| depreciation_amortization | extraction_error | 152 |
| depreciation_amortization | not_applicable | 600 |
| depreciation_amortization | not_reported | 137 |
| depreciation_amortization | ok | 2597 |
| equity | ok | 3485 |
| financial_debt | not_applicable | 600 |
| financial_debt | not_reported | 85 |
| financial_debt | ok | 2800 |
| income_tax_expense | not_reported | 363 |
| income_tax_expense | ok | 3123 |
| net_income | not_reported | 28 |
| net_income | ok | 3458 |
| operating_cash_flow | not_applicable | 600 |
| operating_cash_flow | not_reported | 94 |
| operating_cash_flow | ok | 2792 |
| pre_tax_income | not_reported | 28 |
| pre_tax_income | ok | 3458 |
| revenue | not_applicable | 600 |
| revenue | not_reported | 47 |
| revenue | ok | 2839 |
| total_assets | ok | 3485 |
| total_liabilities_equity | ok | 3485 |

## Avisos de contrato (no bloquean)

| check | columna | casos |
|---|---|---|
| assets_and_cash_non_negative | fundamentals_warnings | 2 |
| depreciation_non_negative | fundamentals_warnings | 4 |
