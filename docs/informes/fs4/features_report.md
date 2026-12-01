# Features de fundamentales: cobertura y colinealidad (FS-4)

Interim de fundamentales `e355915005744793`. IBEX, fechas de decisión semanales. **Con sesgo de supervivencia** (regla 3). Sin ninguna métrica de modelo ni de target. `max_staleness_days = 400` (ADR 0051). Valoraciones apagadas.

Filas: 33512; empresas: 60 (financieras: 10).

## Cobertura por año (% de filas con la feature en estado `ok`)

| year | rows | roe_ttm | roa_ttm | net_margin_ttm | debt_to_assets | revenue_growth_yoy | net_income_growth_yoy | accruals_to_assets | days_since_report | pct_all_8_nonfinancial |
|---|---|---|---|---|---|---|---|---|---|---|
| 2008 | 840 | 0.0 | 0.0 | 0.0 | 59.6 | 0.0 | 0.0 | 0.0 | 82.4 | 0.0 |
| 2009 | 1848 | 75.8 | 56.1 | 56.1 | 66.8 | 0.0 | 0.0 | 53.6 | 92.6 | 0.0 |
| 2010 | 1820 | 91.4 | 68.6 | 68.6 | 68.6 | 58.8 | 79.0 | 62.9 | 94.3 | 66.9 |
| 2011 | 1798 | 87.9 | 67.7 | 67.7 | 68.1 | 65.2 | 85.5 | 61.9 | 92.0 | 71.6 |
| 2012 | 1837 | 87.8 | 65.6 | 65.6 | 66.0 | 62.8 | 82.6 | 61.8 | 91.5 | 72.6 |
| 2013 | 1804 | 88.5 | 68.2 | 68.2 | 67.1 | 67.8 | 88.1 | 63.9 | 91.4 | 74.6 |
| 2014 | 1820 | 88.6 | 65.7 | 65.7 | 65.7 | 65.7 | 88.6 | 61.5 | 91.4 | 76.0 |
| 2015 | 1847 | 84.9 | 61.9 | 61.9 | 64.7 | 61.8 | 84.8 | 59.1 | 91.1 | 73.2 |
| 2016 | 1817 | 90.0 | 67.1 | 67.1 | 65.7 | 61.5 | 84.4 | 62.2 | 91.4 | 69.8 |
| 2017 | 1819 | 91.2 | 70.0 | 70.0 | 69.8 | 69.2 | 90.4 | 63.8 | 91.4 | 79.6 |
| 2018 | 1814 | 88.8 | 68.7 | 68.7 | 71.3 | 68.5 | 88.5 | 65.4 | 91.4 | 81.5 |
| 2019 | 1820 | 91.4 | 71.4 | 71.4 | 71.4 | 68.8 | 88.8 | 71.0 | 91.4 | 85.6 |
| 2020 | 1850 | 91.4 | 71.4 | 71.4 | 71.4 | 71.4 | 91.4 | 71.4 | 91.4 | 89.2 |
| 2021 | 1820 | 91.4 | 73.6 | 73.6 | 73.6 | 73.6 | 91.4 | 73.6 | 91.4 | 89.6 |
| 2022 | 1818 | 91.4 | 74.2 | 74.2 | 74.2 | 72.7 | 89.9 | 74.2 | 91.4 | 87.8 |
| 2023 | 1820 | 91.4 | 71.4 | 71.4 | 71.4 | 71.0 | 91.0 | 71.4 | 91.4 | 88.7 |
| 2024 | 1820 | 88.0 | 68.0 | 68.0 | 68.9 | 68.0 | 88.0 | 68.0 | 91.0 | 85.0 |
| 2025 | 1820 | 88.1 | 68.1 | 68.1 | 68.6 | 65.7 | 85.7 | 68.1 | 91.4 | 82.1 |
| 2026 | 1680 | 88.6 | 68.6 | 68.6 | 68.6 | 68.2 | 88.2 | 68.6 | 91.4 | 85.2 |

## Estados por feature (filas)

| feature | no_report | insufficient_history | ok | stale | not_reported | not_applicable |
|---|---|---|---|---|---|---|
| roe_ttm | 2879 | 1136 | 28978 | 155 | 364 | 0 |
| roa_ttm | 2857 | 885 | 22255 | 155 | 364 | 6996 |
| net_margin_ttm | 2857 | 885 | 22255 | 155 | 364 | 6996 |
| debt_to_assets | 2857 | 0 | 23042 | 155 | 462 | 6996 |
| revenue_growth_yoy | 2857 | 2509 | 20683 | 155 | 312 | 6996 |
| net_income_growth_yoy | 2879 | 3218 | 26948 | 155 | 312 | 0 |
| accruals_to_assets | 2857 | 885 | 21458 | 155 | 1161 | 6996 |
| days_since_report | 2879 | 0 | 30633 | 0 | 0 | 0 |

## Fechas con cobertura < 0,80 (`window_min_coverage`) entre no financieras

| roe_ttm | roa_ttm | net_margin_ttm | debt_to_assets | revenue_growth_yoy | net_income_growth_yoy | accruals_to_assets | days_since_report | dates |
|---|---|---|---|---|---|---|---|---|
| 68 | 68 | 68 | 7 | 136 | 136 | 231 | 7 | 959 |

## Colinealidad

### Las ocho de fundamentales (`ridge_fund`)

Casos completos: 19567. Factores efectivos: **k90 = 6** componentes para el 90 % de la varianza; razón de participación = 5.15.
Autovalores: [2.749, 1.184, 1.092, 0.976, 0.856, 0.658, 0.389, 0.097].

Correlación (rango transversal por fecha):

| feature | roe_ttm | roa_ttm | net_margin_ttm | debt_to_assets | revenue_growth_yoy | net_income_growth_yoy | accruals_to_assets | days_since_report |
|---|---|---|---|---|---|---|---|---|
| roe_ttm | 1.0 | 0.8 | 0.52 | -0.11 | 0.17 | 0.37 | 0.14 | -0.05 |
| roa_ttm | 0.8 | 1.0 | 0.73 | -0.2 | 0.19 | 0.39 | 0.13 | -0.04 |
| net_margin_ttm | 0.52 | 0.73 | 1.0 | 0.2 | 0.11 | 0.33 | 0.23 | 0.04 |
| debt_to_assets | -0.11 | -0.2 | 0.2 | 1.0 | 0.05 | 0.02 | 0.06 | 0.03 |
| revenue_growth_yoy | 0.17 | 0.19 | 0.11 | 0.05 | 1.0 | 0.26 | -0.01 | -0.08 |
| net_income_growth_yoy | 0.37 | 0.39 | 0.33 | 0.02 | 0.26 | 1.0 | 0.13 | -0.01 |
| accruals_to_assets | 0.14 | 0.13 | 0.23 | 0.06 | -0.01 | 0.13 | 1.0 | -0.01 |
| days_since_report | -0.05 | -0.04 | 0.04 | 0.03 | -0.08 | -0.01 | -0.01 | 1.0 |

VIF:

| feature | vif |
|---|---|
| roe_ttm | 3.07 |
| roa_ttm | 6.3 |
| net_margin_ttm | 3.33 |
| debt_to_assets | 1.53 |
| revenue_growth_yoy | 1.11 |
| net_income_growth_yoy | 1.27 |
| accruals_to_assets | 1.08 |
| days_since_report | 1.02 |

### Dieciséis: técnicas + fundamentales (`ridge_price_fund`)

Casos completos: 17236. Factores efectivos: **k90 = 9** componentes para el 90 % de la varianza; razón de participación = 7.46.
Autovalores: [4.02, 2.979, 1.675, 1.347, 1.172, 0.979, 0.889, 0.847, 0.656, 0.406, 0.312, 0.277, 0.188, 0.109, 0.089, 0.055].

Correlación (rango transversal por fecha):

| feature | ret_21d | ret_63d | ret_126d | momentum_12_1 | vol_20 | vol_60 | dist_ma_50 | dist_ma_200 | roe_ttm | roa_ttm | net_margin_ttm | debt_to_assets | revenue_growth_yoy | net_income_growth_yoy | accruals_to_assets | days_since_report |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ret_21d | 1.0 | 0.53 | 0.38 | 0.04 | -0.07 | -0.06 | 0.85 | 0.48 | 0.02 | 0.0 | -0.0 | 0.01 | -0.0 | -0.01 | -0.04 | 0.04 |
| ret_63d | 0.53 | 1.0 | 0.67 | 0.32 | -0.14 | -0.13 | 0.73 | 0.77 | 0.04 | 0.01 | -0.0 | 0.01 | 0.01 | 0.0 | -0.08 | 0.06 |
| ret_126d | 0.38 | 0.67 | 1.0 | 0.58 | -0.18 | -0.19 | 0.51 | 0.92 | 0.07 | 0.02 | -0.0 | 0.02 | 0.01 | 0.05 | -0.08 | 0.03 |
| momentum_12_1 | 0.04 | 0.32 | 0.58 | 1.0 | -0.18 | -0.22 | 0.15 | 0.62 | 0.16 | 0.09 | 0.06 | 0.02 | 0.08 | 0.19 | -0.1 | 0.03 |
| vol_20 | -0.07 | -0.14 | -0.18 | -0.18 | 1.0 | 0.81 | -0.1 | -0.2 | -0.16 | -0.2 | -0.28 | 0.04 | 0.0 | -0.04 | -0.05 | -0.14 |
| vol_60 | -0.06 | -0.13 | -0.19 | -0.22 | 0.81 | 1.0 | -0.09 | -0.21 | -0.18 | -0.22 | -0.33 | 0.02 | 0.0 | -0.04 | -0.04 | -0.16 |
| dist_ma_50 | 0.85 | 0.73 | 0.51 | 0.15 | -0.1 | -0.09 | 1.0 | 0.63 | 0.03 | 0.01 | -0.0 | 0.0 | 0.01 | -0.01 | -0.05 | 0.06 |
| dist_ma_200 | 0.48 | 0.77 | 0.92 | 0.62 | -0.2 | -0.21 | 0.63 | 1.0 | 0.08 | 0.03 | 0.01 | 0.02 | 0.02 | 0.06 | -0.09 | 0.04 |
| roe_ttm | 0.02 | 0.04 | 0.07 | 0.16 | -0.16 | -0.18 | 0.03 | 0.08 | 1.0 | 0.82 | 0.56 | -0.19 | 0.2 | 0.38 | 0.16 | -0.07 |
| roa_ttm | 0.0 | 0.01 | 0.02 | 0.09 | -0.2 | -0.22 | 0.01 | 0.03 | 0.82 | 1.0 | 0.75 | -0.23 | 0.22 | 0.37 | 0.17 | -0.06 |
| net_margin_ttm | -0.0 | -0.0 | -0.0 | 0.06 | -0.28 | -0.33 | -0.0 | 0.01 | 0.56 | 0.75 | 1.0 | 0.19 | 0.13 | 0.32 | 0.24 | 0.04 |
| debt_to_assets | 0.01 | 0.01 | 0.02 | 0.02 | 0.04 | 0.02 | 0.0 | 0.02 | -0.19 | -0.23 | 0.19 | 1.0 | 0.02 | 0.02 | -0.02 | 0.07 |
| revenue_growth_yoy | -0.0 | 0.01 | 0.01 | 0.08 | 0.0 | 0.0 | 0.01 | 0.02 | 0.2 | 0.22 | 0.13 | 0.02 | 1.0 | 0.26 | -0.01 | -0.09 |
| net_income_growth_yoy | -0.01 | 0.0 | 0.05 | 0.19 | -0.04 | -0.04 | -0.01 | 0.06 | 0.38 | 0.37 | 0.32 | 0.02 | 0.26 | 1.0 | 0.14 | -0.02 |
| accruals_to_assets | -0.04 | -0.08 | -0.08 | -0.1 | -0.05 | -0.04 | -0.05 | -0.09 | 0.16 | 0.17 | 0.24 | -0.02 | -0.01 | 0.14 | 1.0 | 0.03 |
| days_since_report | 0.04 | 0.06 | 0.03 | 0.03 | -0.14 | -0.16 | 0.06 | 0.04 | -0.07 | -0.06 | 0.04 | 0.07 | -0.09 | -0.02 | 0.03 | 1.0 |

VIF:

| feature | vif |
|---|---|
| ret_21d | 3.79 |
| ret_63d | 3.47 |
| ret_126d | 7.03 |
| momentum_12_1 | 2.15 |
| vol_20 | 2.91 |
| vol_60 | 3.1 |
| dist_ma_50 | 5.83 |
| dist_ma_200 | 12.27 |
| roe_ttm | 3.24 |
| roa_ttm | 6.77 |
| net_margin_ttm | 4.07 |
| debt_to_assets | 1.65 |
| revenue_growth_yoy | 1.13 |
| net_income_growth_yoy | 1.3 |
| accruals_to_assets | 1.12 |
| days_since_report | 1.06 |
