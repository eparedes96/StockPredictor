# CV-8: Ridge y baselines, ibex35 h90 (ablación robust_z)

**con sesgo de supervivencia. no concluyente por diseño** (MDE frente al efecto de interés 0.05). Ningún resultado es una recomendación de inversión.

- Dataset `7b01f60ebc6048dd`, config `1f344f21ebed81d3`, commit `eefac8d8540ab1847ef4593c8705d0cdc55112a4`, folds 15, N_eff por fold 4 a 5.
- La evaluación **agrupa las predicciones de todos los folds**; nada se interpreta por fold.
- Test final **no abierto**. Filas de test agrupadas: 26144.

## RankIC frente a `y_cs` (contraste principal: submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 801 | 0.0337 | [-0.0439, 0.1112] | 0.3916 | 0.1104 | no concluyente | 0.1459 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 801 | 0.0127 | [-0.0688, 0.0942] | 0.7971 | 0.1160 | no concluyente | 0.6623 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 801 | -0.0264 | [-0.0905, 0.0376] | 0.3635 | 0.0912 | no concluyente | 0.2258 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 801 | 0.0310 | [-0.0589, 0.1208] | 0.5117 | 0.1279 | no concluyente | 0.2118 | con sesgo de supervivencia; no concluyente por diseño |

### Solo filas sin `close_only` (`usable_adj_only`, sin reajustar)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 801 | 0.0309 | [-0.0542, 0.1161] | 0.4834 | 0.1212 | no concluyente | 0.2418 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 801 | 0.0127 | [-0.0688, 0.0942] | 0.7971 | 0.1160 | no concluyente | 0.6623 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 801 | -0.0260 | [-0.0903, 0.0383] | 0.3980 | 0.0916 | no concluyente | 0.2557 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 801 | 0.0299 | [-0.0601, 0.1199] | 0.5254 | 0.1281 | no concluyente | 0.2517 | con sesgo de supervivencia; no concluyente por diseño |

## Comparaciones confirmatorias: Ridge menos cada baseline (diferencia de RankIC)

| comparación | fechas | diferencia media | IC 95 % | p principal | MDE | etiqueta |
|---|---|---|---|---|---|---|
| pred_cs_vs_momentum_12_1 | 801 | 0.0182 | [-0.0573, 0.0938] | 0.6136 | 0.1076 | no concluyente |
| pred_cs_vs_reversal_1m | 801 | 0.0588 | [-0.0582, 0.1758] | 0.3333 | 0.1666 | no concluyente |
| pred_cs_vs_low_vol_60 | 801 | 0.0010 | [-0.0343, 0.0364] | 0.6878 | 0.0503 | no concluyente |

## Retorno absoluto (aparte): `pred_cs + media histórica expansiva` frente a la media

| pronóstico | RMSE | MAE | R² fuera de muestra frente a la media |
|---|---|---|---|
| composed_pred_abs | 0.17192 [0.15322, 0.19180] | 0.12294 | -0.0195 [-0.0599, 0.0084] |
| expanding_historical_mean | 0.17027 [0.15143, 0.18964] | 0.12120 |  [, ] |

- Equiponderada: sin información transversal: su pronóstico absoluto coincide con la media histórica expansiva; se distingue en CV-10 por retornos de cartera.
- Índice de precio: no evaluado: el interim no trae la serie del índice (docs/limitaciones.md).

## Qué no se puede concluir

- Con el MDE de este diseño, un RankIC por debajo del MDE no distingue señal de ruido, y el sesgo de supervivencia puede inflarlo; un valor positivo no es evidencia.
- Los folds comparten ciclo de mercado; N_eff es bajo. Ver `docs/limitaciones.md`.
