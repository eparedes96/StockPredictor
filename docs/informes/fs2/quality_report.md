# Calidad del interim de fundamentales `2eabf4e536ee4e28`

Versión de código `fs2.1`, contrato `1`. Cifras medidas sobre la instantánea indicada en el manifiesto.

## Informes (filings)

- Documentos leídos del raw: 2030 (sin `company_id`: 55; sin periodo: 273).
- Informes en la tabla: 1702 (3 desplazados por otro emisor de la misma empresa y periodo).
- Estado de lectura: {'ok': 1699}.
- Con `available_at` estimado (publicación ausente o anterior al cierre): 2.
- Retraso de publicación observado (informes con fecha real, n = 1697): p5 24.0, mediana 47.0, p95 60.0 días. Retraso conservador aplicado: **122 días** ({'fallback_days': 122, 'n_observed': 1443, 'cutoff': '2023-11-06', 'percentile_observed_days': 60}).
- Taxonomías leídas: {'ipp-enc-2008-01-01': 118, 'ipp-gen-2008-01-01': 603, 'ipp-seg-2008-01-01': 16, 'ipp_en_2016-06-01': 39, 'ipp_en_2019-01-01': 101, 'ipp_ge_2016-06-01': 202, 'ipp_ge_2019-01-01': 599, 'ipp_se_2016-06-01': 5, 'ipp_se_2019-01-01': 16}.

## Valores

- Filas: 39560 (37330 primeras versiones; 2230 versiones posteriores por reexpresión en 553 informes).
- Reexpresiones por concepto: {'cash': 106, 'depreciation_amortization': 210, 'equity': 119, 'financial_debt': 134, 'income_tax_expense': 321, 'net_income': 186, 'operating_cash_flow': 235, 'pre_tax_income': 368, 'revenue': 293, 'total_assets': 129, 'total_liabilities_equity': 129}.
- Identidad contable (activo = pasivo + patrimonio, tolerancia 0.5%): 0 de 3393 no cuadran.
- Informes con activo por ámbito: {'consolidated': 1695, 'individual': 1698}.

| concepto | estado | n (primera versión) |
|---|---|---|
| cash | not_applicable | 600 |
| cash | not_reported | 94 |
| cash | ok | 2700 |
| depreciation_amortization | extraction_error | 144 |
| depreciation_amortization | not_applicable | 600 |
| depreciation_amortization | not_reported | 136 |
| depreciation_amortization | ok | 2514 |
| equity | ok | 3393 |
| financial_debt | not_applicable | 600 |
| financial_debt | not_reported | 85 |
| financial_debt | ok | 2708 |
| income_tax_expense | not_reported | 360 |
| income_tax_expense | ok | 3034 |
| net_income | not_reported | 28 |
| net_income | ok | 3366 |
| operating_cash_flow | not_applicable | 600 |
| operating_cash_flow | not_reported | 94 |
| operating_cash_flow | ok | 2700 |
| pre_tax_income | not_reported | 28 |
| pre_tax_income | ok | 3366 |
| revenue | not_applicable | 600 |
| revenue | not_reported | 47 |
| revenue | ok | 2747 |
| total_assets | ok | 3393 |
| total_liabilities_equity | ok | 3393 |

## Avisos de contrato (no bloquean)

| check | columna | casos |
|---|---|---|
| assets_and_cash_non_negative | fundamentals_warnings | 2 |
| depreciation_non_negative | fundamentals_warnings | 4 |
