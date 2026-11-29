# CV-8: Ridge y baselines, ibex35 h90 (ablación no_close_only)

**con sesgo de supervivencia. no concluyente por diseño** (MDE frente al efecto de interés 0.05). Ningún resultado es una recomendación de inversión.

- Dataset `7b01f60ebc6048dd`, config `dab6c88a0cadc86e`, commit `eefac8d8540ab1847ef4593c8705d0cdc55112a4`, folds 15, N_eff por fold 4 a 5.
- La evaluación **agrupa las predicciones de todos los folds**; nada se interpreta por fold.
- Test final **no abierto**. Filas de test agrupadas: 23196.

## RankIC frente a `y_cs` (contraste principal: submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 801 | 0.0441 | [-0.0430, 0.1313] | 0.3349 | 0.1241 | no concluyente | 0.0719 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 801 | 0.0127 | [-0.0688, 0.0942] | 0.7971 | 0.1160 | no concluyente | 0.6623 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 801 | -0.0260 | [-0.0903, 0.0383] | 0.3980 | 0.0916 | no concluyente | 0.2557 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 801 | 0.0299 | [-0.0601, 0.1199] | 0.5254 | 0.1281 | no concluyente | 0.2517 | con sesgo de supervivencia; no concluyente por diseño |

### Solo filas sin `close_only` (`usable_adj_only`, sin reajustar)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 801 | 0.0441 | [-0.0430, 0.1313] | 0.3349 | 0.1241 | no concluyente | 0.0719 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 801 | 0.0127 | [-0.0688, 0.0942] | 0.7971 | 0.1160 | no concluyente | 0.6623 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 801 | -0.0260 | [-0.0903, 0.0383] | 0.3980 | 0.0916 | no concluyente | 0.2557 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 801 | 0.0299 | [-0.0601, 0.1199] | 0.5254 | 0.1281 | no concluyente | 0.2517 | con sesgo de supervivencia; no concluyente por diseño |

## Comparaciones confirmatorias: Ridge menos cada baseline (diferencia de RankIC)

| comparación | fechas | diferencia media | IC 95 % | p principal | MDE | etiqueta |
|---|---|---|---|---|---|---|
| pred_cs_vs_momentum_12_1 | 801 | 0.0314 | [-0.0332, 0.0961] | 0.3093 | 0.0921 | no concluyente |
| pred_cs_vs_reversal_1m | 801 | 0.0701 | [-0.0532, 0.1934] | 0.2488 | 0.1755 | no concluyente |
| pred_cs_vs_low_vol_60 | 801 | 0.0142 | [-0.0202, 0.0486] | 0.5150 | 0.0490 | sin señal con potencia suficiente |

## Retorno absoluto (aparte): `pred_cs + media histórica expansiva` frente a la media

| pronóstico | RMSE | MAE | R² fuera de muestra frente a la media |
|---|---|---|---|
| composed_pred_abs | 0.16475 [0.14674, 0.18551] | 0.11852 | -0.0027 [-0.0195, 0.0097] |
| expanding_historical_mean | 0.16452 [0.14623, 0.18528] | 0.11833 |  [, ] |

- Equiponderada: sin información transversal: su pronóstico absoluto coincide con la media histórica expansiva; se distingue en CV-10 por retornos de cartera.
- Índice de precio: no evaluado: el interim no trae la serie del índice (docs/limitaciones.md).

## Qué no se puede concluir

- Con el MDE de este diseño, un RankIC por debajo del MDE no distingue señal de ruido, y el sesgo de supervivencia puede inflarlo; un valor positivo no es evidencia.
- Los folds comparten ciclo de mercado; N_eff es bajo. Ver `docs/limitaciones.md`.
