# Cobertura de la alineación de fundamentales (FS-3)

Interim de fundamentales `e355915005744793`. IBEX, fechas de decisión semanales, desde la primera publicación. **Con sesgo de supervivencia** (regla 3). `max_staleness_days = 400` (ADR 0051, no se ha ajustado).

Filas: 33512; empresas: 60; informes: 1748 (2 con `available_at` estimado).
Percentil 95 del retraso observado antes del bloque reservado: 61.0 días (la regla de ADR 0051 usa el máximo con 122).

## Por año
| year | rows | pct_fresh_report | pct_stale | pct_no_report | pct_individual | pct_net_income_ttm_ok | pct_revenue_ttm_ok | pct_total_assets_t0_ok | median_days_since_report |
|---|---|---|---|---|---|---|---|---|---|
| 2008 | 840 | 82.4 | 0.0 | 17.6 | 0.0 | 0.0 | 0.0 | 100.0 | 72.0 |
| 2009 | 1848 | 92.6 | 0.0 | 7.4 | 0.0 | 81.8 | 60.5 | 100.0 | 92.0 |
| 2010 | 1820 | 94.3 | 0.0 | 5.7 | 0.0 | 97.0 | 72.7 | 100.0 | 91.5 |
| 2011 | 1798 | 92.0 | 0.0 | 8.0 | 0.0 | 95.6 | 73.6 | 100.0 | 91.5 |
| 2012 | 1837 | 91.5 | 0.0 | 8.5 | 0.0 | 96.0 | 71.7 | 100.0 | 91.0 |
| 2013 | 1804 | 91.4 | 0.0 | 8.6 | 0.0 | 96.8 | 74.7 | 100.0 | 91.5 |
| 2014 | 1820 | 91.4 | 0.0 | 8.6 | 0.0 | 96.9 | 71.9 | 100.0 | 92.0 |
| 2015 | 1847 | 90.3 | 0.9 | 8.9 | 0.0 | 93.2 | 68.0 | 99.0 | 93.0 |
| 2016 | 1817 | 91.4 | 0.0 | 8.6 | 0.0 | 98.4 | 73.4 | 100.0 | 91.0 |
| 2017 | 1819 | 91.4 | 0.0 | 8.6 | 0.0 | 99.8 | 76.5 | 100.0 | 91.0 |
| 2018 | 1814 | 91.4 | 0.0 | 8.6 | 0.0 | 97.2 | 75.2 | 100.0 | 91.0 |
| 2019 | 1820 | 91.4 | 0.0 | 8.6 | 0.0 | 100.0 | 78.1 | 100.0 | 91.5 |
| 2020 | 1850 | 91.4 | 0.0 | 8.6 | 0.0 | 100.0 | 78.1 | 100.0 | 92.0 |
| 2021 | 1820 | 91.4 | 0.0 | 8.6 | 0.0 | 100.0 | 80.5 | 100.0 | 91.0 |
| 2022 | 1818 | 91.4 | 0.0 | 8.6 | 0.0 | 100.0 | 81.2 | 100.0 | 92.0 |
| 2023 | 1820 | 91.4 | 0.0 | 8.6 | 0.0 | 100.0 | 78.1 | 100.0 | 92.0 |
| 2024 | 1820 | 88.9 | 2.1 | 9.0 | 0.0 | 96.7 | 74.7 | 97.6 | 93.0 |
| 2025 | 1820 | 88.6 | 2.9 | 8.6 | 0.0 | 96.4 | 74.5 | 96.9 | 92.5 |
| 2026 | 1680 | 88.6 | 2.9 | 8.6 | 0.0 | 96.9 | 75.0 | 96.9 | 86.0 |

## Estado de las cantidades (filas)
| quantity | null | insufficient_history | ok | stale | not_reported | not_applicable |
|---|---|---|---|---|---|---|
| net_income_ttm | 2879 | 1136 | 28978 | 155 | 364 | 0 |
| revenue_ttm | 2879 | 885 | 22255 | 155 | 364 | 6974 |
| operating_cash_flow_ttm | 2879 | 885 | 21458 | 155 | 1161 | 6974 |

## Reexpresiones
Filas con TTM de resultado neto en ambas políticas: 28978; difieren en 5.27 % (versión conocida frente a primera publicación).

## Años con TTM de resultado neto utilizable por empresa
Empresas por debajo de 4 años (`plan_b_min_years_fundamentals`): 12 de 56.

| company_id | years_net_income_ttm |
|---|---|
| es_union_fenosa | 0.2 |
| es_masmovil | 1.2 |
| es_ence | 1.8 |
| es_puig | 1.8 |
| es_banesto | 1.9 |
| es_iberia | 1.9 |
| es_almirall | 2.0 |
| es_jazztel | 2.2 |
| es_pharmamar | 2.2 |
| es_iberdrola_renovables | 2.4 |
| es_ebro_foods | 3.3 |
| es_unicaja | 3.9 |
| es_cie_automotive | 4.0 |
| es_logista | 4.0 |
| es_acciona_energia | 4.5 |
| es_rovi | 5.0 |
| es_fluidra | 5.7 |
| es_abengoa | 5.8 |
| es_solaria | 6.1 |
| es_bme | 6.3 |
| es_fcc | 6.5 |
| es_dia | 6.8 |
| es_ohl | 7.3 |
| es_viscofan | 7.5 |
| es_melia | 8.0 |
| es_bankia | 8.1 |
| es_banco_popular | 8.3 |
| es_abertis | 9.2 |
| es_colonial | 9.5 |
| es_tecnicas_reunidas | 10.3 |
| es_cellnex | 10.5 |
| es_inditex | 10.7 |
| es_aena | 10.8 |
| es_merlin | 11.0 |
| es_telecinco | 11.4 |
| es_sacyr | 11.8 |
| es_gamesa | 11.9 |
| es_ferrovial | 15.2 |
| es_amadeus_it | 15.8 |
| es_acerinox | 16.3 |
| es_endesa | 16.8 |
| es_acciona | 17.7 |
| es_acs | 17.8 |
| es_banco_sabadell | 17.8 |
| es_bankinter | 17.8 |
| es_caixabank | 17.8 |
| es_enagas | 17.8 |
| es_grifols | 17.8 |
| es_iberdrola | 17.8 |
| es_indra | 17.8 |
| es_redeia | 17.8 |
| es_repsol | 17.8 |
| es_santander | 17.8 |
| es_telefonica | 17.8 |
| es_bbva | 17.9 |
| es_mapfre | 17.9 |
