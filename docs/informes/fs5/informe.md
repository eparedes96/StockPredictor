# FS-5: ablación pre-registrada, precio frente a fundamentales (IBEX 35)

**con sesgo de supervivencia.** Investigación cuantitativa; ninguna cifra es una recomendación de inversión. Test final **no abierto**. Costes y liquidez: supuestos (ADR 0028).

## Veredicto pre-registrado: **los fundamentales no aportan sobre baja volatilidad 60**

Criterio (ADR 0051): `ridge_price_fund` supera a `low_vol_60` con Holm (α familiar 0,05, 2 contrastes, p del bootstrap por bloques) **y** diferencia de RankIC > 0 **y** diferencia neta de costes > 0 (conjunto común, escenario `mid`, régimen `today`).

| horizonte | diferencia RankIC (submuestras) | p bootstrap | p Holm | p deflactado (Bonferroni por hashes) | hashes en el horizonte | diferencia neta anual (today/mid) | MDE | Holm rechaza | cumple |
|---|---|---|---|---|---|---|---|---|---|
| h90 | 0.007 | 0.538 | 1.000 | 1.000 | 7 | -0.8 % | 0.048 | no | no |
| h365 | 0.000 | 0.972 | 1.000 | 1.000 | 5 | -1.2 % | 0.126 | no | no |

La columna deflactada **no** es el criterio de éxito (exigirla lo haría imposible con este MDE); se muestra para que el lector vea cuánto se diluye.

## h90

Dataset `61305fd410c7e3df`, interim de precios `143fa5ab0f3395d1`, fundamentales `e355915005744793`, commit `2351b8ce0c0ba31858663838e4410ea7942df47c`. Folds 15, N_eff por fold [4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 5], filas de test agrupadas 26144. Hashes gastados en este horizonte tras el run: 7 de 10 (nuevos en FS-5: 3).

### RankIC frente a `y_cs` (submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | permutación p |
|---|---|---|---|---|---|---|---|
| low_vol_60 | 801 | 0.031 | [-0.059, 0.121] | 0.512 | 0.128 | no concluyente | 0.212 |
| momentum_12_1 | 801 | 0.013 | [-0.069, 0.094] | 0.797 | 0.116 | no concluyente | 0.662 |
| pred_ridge_fund | 749 | -0.026 | [-0.084, 0.032] | 0.331 | 0.082 | no concluyente | 0.229 |
| pred_ridge_price | 801 | 0.044 | [-0.036, 0.124] | 0.308 | 0.114 | no concluyente | 0.058 |
| pred_ridge_price_fund | 801 | 0.032 | [-0.050, 0.115] | 0.455 | 0.118 | no concluyente | 0.167 |
| reversal_1m | 801 | -0.026 | [-0.091, 0.038] | 0.363 | 0.091 | no concluyente | 0.226 |

### Contrastes (diferencia de RankIC)

| contraste | rol | fechas | diferencia (submuestras) | IC 95 % | p principal | p bootstrap | MDE | etiqueta |
|---|---|---|---|---|---|---|---|---|
| pred_ridge_fund_vs_low_vol_60 | secondary | 749 | -0.060 | [-0.145, 0.025] | 0.147 | 0.079 | 0.121 | no concluyente |
| pred_ridge_price_fund_vs_low_vol_60 | confirmatory | 801 | 0.007 | [-0.026, 0.041] | 0.694 | 0.538 | 0.048 | sin señal con potencia suficiente |
| pred_ridge_price_fund_vs_pred_ridge_price | secondary | 801 | -0.011 | [-0.025, 0.002] | 0.138 | 0.016 | 0.020 | sin señal con potencia suficiente |
| pred_ridge_price_vs_low_vol_60 | context | 801 | 0.015 | [-0.018, 0.048] | 0.453 | 0.161 | 0.047 | sin señal con potencia suficiente |

### Cartera larga (tercil alto) neta, conjunto común de 23325 filas, 184 rebalanceos mensuales (supuestos de coste)

| señal | retorno bruto anual | neto anual today/mid | neto anual epoch/mid | dif. con baja vol. (today/mid) [IC 95 %] | R² del exceso explicado por baja vol. | beta | alfa residual anual |
|---|---|---|---|---|---|---|---|
| low_vol_60 | 9.4 % | 7.7 % | 8.1 % | 0.0 % [0.0 %; 0.0 %] | — | — | — |
| pred_ridge_fund | 2.7 % | 1.6 % | 1.9 % | -6.1 % [-12.2 %; -0.7 %] | 0.12 | 0.27 | -5.1 % |
| pred_ridge_price | 9.9 % | 7.6 % | 8.1 % | -0.1 % [-2.3 %; 2.0 %] | 0.82 | 0.89 | 0.8 % |
| pred_ridge_price_fund | 9.3 % | 6.9 % | 7.5 % | -0.8 % [-3.0 %; 1.8 %] | 0.79 | 0.89 | 0.2 % |
### Fracción imputada por fold (`ridge_price_fund`; mediana del train, ADR 0058)

Nulo del rango transversal que el imputador rellena con la mediana del train de cada fold. Las cinco ratios no comunes son `not_applicable` para las financieras (10 empresas).

| columna | train, media entre folds | train, máx. | test, media | test, mín.-máx. |
|---|---|---|---|---|
| accruals_to_assets_rank | 73.4 % | 100.0 % | 39.7 % | 26.5 % a 93.0 % |
| days_since_report_rank | 55.5 % | 100.0 % | 10.5 % | 6.2 % a 35.0 % |
| debt_to_assets_rank | 67.1 % | 100.0 % | 32.5 % | 26.5 % a 53.0 % |
| net_income_growth_yoy_rank | 68.5 % | 100.0 % | 23.1 % | 8.8 % a 100.0 % |
| net_margin_ttm_rank | 71.4 % | 100.0 % | 36.5 % | 26.5 % a 92.7 % |
| revenue_growth_yoy_rank | 76.7 % | 100.0 % | 41.8 % | 26.5 % a 100.0 % |
| roa_ttm_rank | 71.4 % | 100.0 % | 36.5 % | 26.5 % a 92.7 % |
| roe_ttm_rank | 61.2 % | 100.0 % | 16.0 % | 8.7 % a 89.8 % |

## h365

Dataset `b842b94c5f9e0391`, interim de precios `143fa5ab0f3395d1`, fundamentales `e355915005744793`, commit `2351b8ce0c0ba31858663838e4410ea7942df47c`. Folds 13, N_eff por fold [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2], filas de test agrupadas 5297. Hashes gastados en este horizonte tras el run: 5 de 10 (nuevos en FS-5: 3).

### RankIC frente a `y_cs` (submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | permutación p |
|---|---|---|---|---|---|---|---|
| low_vol_60 | 166 | 0.048 | [-0.154, 0.251] | 0.585 | 0.282 | no concluyente | 0.307 |
| momentum_12_1 | 166 | -0.017 | [-0.200, 0.166] | 0.779 | 0.256 | no concluyente | 0.670 |
| pred_ridge_fund | 154 | -0.066 | [-0.198, 0.066] | 0.170 | 0.184 | no concluyente | 0.082 |
| pred_ridge_price | 166 | 0.053 | [-0.150, 0.257] | 0.608 | 0.284 | no concluyente | 0.302 |
| pred_ridge_price_fund | 166 | 0.036 | [-0.171, 0.242] | 0.779 | 0.288 | no concluyente | 0.591 |
| reversal_1m | 166 | -0.009 | [-0.177, 0.159] | 0.742 | 0.234 | no concluyente | 0.616 |

### Contrastes (diferencia de RankIC)

| contraste | rol | fechas | diferencia (submuestras) | IC 95 % | p principal | p bootstrap | MDE | etiqueta |
|---|---|---|---|---|---|---|---|---|
| pred_ridge_fund_vs_low_vol_60 | secondary | 154 | -0.109 | [-0.288, 0.071] | 0.179 | 0.067 | 0.250 | no concluyente |
| pred_ridge_price_fund_vs_low_vol_60 | confirmatory | 166 | 0.000 | [-0.090, 0.090] | 0.595 | 0.972 | 0.126 | no concluyente |
| pred_ridge_price_fund_vs_pred_ridge_price | secondary | 166 | -0.018 | [-0.046, 0.011] | 0.165 | 0.014 | 0.040 | sin señal con potencia suficiente |
| pred_ridge_price_vs_low_vol_60 | context | 166 | 0.007 | [-0.074, 0.088] | 0.674 | 0.797 | 0.113 | no concluyente |

### Cartera larga (tercil alto) neta, conjunto común de 4830 filas, 165 rebalanceos mensuales (supuestos de coste)

| señal | retorno bruto anual | neto anual today/mid | neto anual epoch/mid | dif. con baja vol. (today/mid) [IC 95 %] | R² del exceso explicado por baja vol. | beta | alfa residual anual |
|---|---|---|---|---|---|---|---|
| low_vol_60 | 10.5 % | 8.8 % | 9.2 % | 0.0 % [0.0 %; 0.0 %] | — | — | — |
| pred_ridge_fund | 8.1 % | 6.9 % | 7.2 % | -2.0 % [-8.7 %; 1.8 %] | 0.25 | 0.43 | -1.5 % |
| pred_ridge_price | 10.7 % | 8.4 % | 9.0 % | -0.4 % [-3.3 %; 3.0 %] | 0.72 | 0.85 | 0.5 % |
| pred_ridge_price_fund | 9.8 % | 7.7 % | 8.2 % | -1.2 % [-4.0 %; 1.7 %] | 0.71 | 0.89 | -0.5 % |
### Fracción imputada por fold (`ridge_price_fund`; mediana del train, ADR 0058)

Nulo del rango transversal que el imputador rellena con la mediana del train de cada fold. Las cinco ratios no comunes son `not_applicable` para las financieras (10 empresas).

| columna | train, media entre folds | train, máx. | test, media | test, mín.-máx. |
|---|---|---|---|---|
| accruals_to_assets_rank | 76.1 % | 100.0 % | 36.8 % | 26.5 % a 45.1 % |
| days_since_report_rank | 59.2 % | 100.0 % | 8.8 % | 5.5 % a 9.9 % |
| debt_to_assets_rank | 69.6 % | 100.0 % | 30.8 % | 26.5 % a 35.4 % |
| net_income_growth_yoy_rank | 72.8 % | 100.0 % | 20.0 % | 9.1 % a 100.0 % |
| net_margin_ttm_rank | 74.2 % | 100.0 % | 33.0 % | 26.5 % a 42.0 % |
| revenue_growth_yoy_rank | 79.7 % | 100.0 % | 39.2 % | 27.2 % a 100.0 % |
| roa_ttm_rank | 74.2 % | 100.0 % | 33.0 % | 26.5 % a 42.0 % |
| roe_ttm_rank | 65.3 % | 100.0 % | 11.9 % | 8.8 % a 19.8 % |

## Qué no se puede concluir

- El MDE de este diseño (h90 ≈ 0,12; h365 ≈ 0,26 en el IBEX, ADR 0037) supera el efecto de interés 0,05: un resultado nulo no prueba ausencia de señal y uno positivo no es evidencia sin confirmación hacia delante.
- Los dos horizontes comparten ciclo y datos; las 16 features de `ridge_price_fund` frente a N_eff ≈ 13 a h365 exigen leer diferencias pequeñas con cautela.
- Los fundamentales proceden de la CNMV (semestrales, `available_at` real donde existe); la cobertura y los valores imputados se informan en `imputation_share.csv` de cada run.
- El sesgo de supervivencia residual (empresas salidas sin precios) y la exclusión de nombres sin etiqueta inflan carteras y RankIC.
