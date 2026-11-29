# CV-9: LightGBM (prueba de interfaz, hiperparámetros fijos), ibex35 h365

**con sesgo de supervivencia. no concluyente por diseño** (MDE frente al efecto de interés 0.05). Ningún resultado es una recomendación de inversión.

- Dataset `3430092250d7d812`, config `b0f46180500413a5`, commit `e2ab289f31645ddb17e26a3c16293e9494f6505d`, folds 13, N_eff por fold 1 a 2.
- La evaluación **agrupa las predicciones de todos los folds**; nada se interpreta por fold.
- Test final **no abierto**. Filas de test agrupadas: 5297.

## RankIC frente a `y_cs` (contraste principal: submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 166 | 0.0726 | [-0.0943, 0.2394] | 0.4039 | 0.2330 | no concluyente | 0.1858 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 166 | -0.0168 | [-0.2001, 0.1665] | 0.7793 | 0.2559 | no concluyente | 0.6703 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 166 | -0.0091 | [-0.1769, 0.1586] | 0.7416 | 0.2342 | no concluyente | 0.6164 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 166 | 0.0483 | [-0.1540, 0.2505] | 0.5850 | 0.2824 | no concluyente | 0.3067 | con sesgo de supervivencia; no concluyente por diseño |

### Solo filas sin `close_only` (`usable_adj_only`, sin reajustar)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 166 | 0.0221 | [-0.1561, 0.2004] | 0.6355 | 0.2489 | no concluyente | 0.4166 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 166 | -0.0168 | [-0.2001, 0.1665] | 0.7793 | 0.2559 | no concluyente | 0.6703 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 166 | -0.0087 | [-0.1774, 0.1600] | 0.7432 | 0.2355 | no concluyente | 0.5814 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 166 | 0.0489 | [-0.1549, 0.2528] | 0.6345 | 0.2846 | no concluyente | 0.3796 | con sesgo de supervivencia; no concluyente por diseño |

## Comparaciones confirmatorias

Ninguna: LightGBM es solo una prueba de interfaz y no es candidato (ADR 0038, 0046). Las filas de baselines de la tabla anterior se calculan sobre las mismas filas.

## Retorno absoluto (aparte): `pred_cs + media histórica expansiva` frente a la media

| pronóstico | RMSE | MAE | R² fuera de muestra frente a la media |
|---|---|---|---|
| composed_pred_abs | 0.32706 [0.28622, 0.36590] | 0.24515 | -0.0073 [-0.0510, 0.0470] |
| expanding_historical_mean | 0.32587 [0.28644, 0.36734] | 0.24384 |  [, ] |

- Equiponderada: sin información transversal: su pronóstico absoluto coincide con la media histórica expansiva; se distingue en CV-10 por retornos de cartera.
- Índice de precio: no evaluado: el interim no trae la serie del índice (docs/limitaciones.md).

## Qué no se puede concluir

- Con el MDE de este diseño, un RankIC por debajo del MDE no distingue señal de ruido, y el sesgo de supervivencia puede inflarlo; un valor positivo no es evidencia.
- Los folds comparten ciclo de mercado; N_eff es bajo. Ver `docs/limitaciones.md`.
