# CV-8: Ridge y baselines, ibex35 h365

**con sesgo de supervivencia. no concluyente por diseño** (MDE frente al efecto de interés 0.05). Ningún resultado es una recomendación de inversión.

- Dataset `3430092250d7d812`, config `d9d83615659b1325`, commit `eefac8d8540ab1847ef4593c8705d0cdc55112a4`, folds 13, N_eff por fold 1 a 2.
- La evaluación **agrupa las predicciones de todos los folds**; nada se interpreta por fold.
- Test final **no abierto**. Filas de test agrupadas: 5297.

## RankIC frente a `y_cs` (contraste principal: submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 166 | 0.0532 | [-0.1505, 0.2569] | 0.6076 | 0.2844 | no concluyente | 0.3017 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 166 | -0.0168 | [-0.2001, 0.1665] | 0.7793 | 0.2559 | no concluyente | 0.6703 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 166 | -0.0091 | [-0.1769, 0.1586] | 0.7416 | 0.2342 | no concluyente | 0.6164 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 166 | 0.0483 | [-0.1540, 0.2505] | 0.5850 | 0.2824 | no concluyente | 0.3067 | con sesgo de supervivencia; no concluyente por diseño |

### Solo filas sin `close_only` (`usable_adj_only`, sin reajustar)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 166 | 0.0563 | [-0.1582, 0.2709] | 0.6509 | 0.2996 | no concluyente | 0.3327 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 166 | -0.0168 | [-0.2001, 0.1665] | 0.7793 | 0.2559 | no concluyente | 0.6703 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 166 | -0.0087 | [-0.1774, 0.1600] | 0.7432 | 0.2355 | no concluyente | 0.5814 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 166 | 0.0489 | [-0.1549, 0.2528] | 0.6345 | 0.2846 | no concluyente | 0.3796 | con sesgo de supervivencia; no concluyente por diseño |

## Comparaciones confirmatorias: Ridge menos cada baseline (diferencia de RankIC)

| comparación | fechas | diferencia media | IC 95 % | p principal | MDE | etiqueta |
|---|---|---|---|---|---|---|
| pred_cs_vs_momentum_12_1 | 166 | 0.0732 | [-0.0695, 0.2158] | 0.2466 | 0.1991 | no concluyente |
| pred_cs_vs_reversal_1m | 166 | 0.0647 | [-0.2596, 0.3890] | 0.7393 | 0.4528 | no concluyente |
| pred_cs_vs_low_vol_60 | 166 | 0.0073 | [-0.0737, 0.0883] | 0.6738 | 0.1132 | no concluyente |

## Retorno absoluto (aparte): `pred_cs + media histórica expansiva` frente a la media

| pronóstico | RMSE | MAE | R² fuera de muestra frente a la media |
|---|---|---|---|
| composed_pred_abs | 0.32663 [0.28594, 0.36704] | 0.24487 | -0.0047 [-0.0373, 0.0356] |
| expanding_historical_mean | 0.32587 [0.28644, 0.36734] | 0.24384 |  [, ] |

- Equiponderada: sin información transversal: su pronóstico absoluto coincide con la media histórica expansiva; se distingue en CV-10 por retornos de cartera.
- Índice de precio: no evaluado: el interim no trae la serie del índice (docs/limitaciones.md).

## Qué no se puede concluir

- Con el MDE de este diseño, un RankIC por debajo del MDE no distingue señal de ruido, y el sesgo de supervivencia puede inflarlo; un valor positivo no es evidencia.
- Los folds comparten ciclo de mercado; N_eff es bajo. Ver `docs/limitaciones.md`.
