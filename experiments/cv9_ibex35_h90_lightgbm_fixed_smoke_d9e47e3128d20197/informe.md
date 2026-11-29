# CV-9: LightGBM (prueba de interfaz, hiperparámetros fijos), ibex35 h90

**con sesgo de supervivencia. no concluyente por diseño** (MDE frente al efecto de interés 0.05). Ningún resultado es una recomendación de inversión.

- Dataset `7b01f60ebc6048dd`, config `d9e47e3128d20197`, commit `22e1ccd39e05cdc7c880c7a6eb821f7bfa15e928`, folds 15, N_eff por fold 4 a 5.
- La evaluación **agrupa las predicciones de todos los folds**; nada se interpreta por fold.
- Test final **no abierto**. Filas de test agrupadas: 26144.

## RankIC frente a `y_cs` (contraste principal: submuestras no solapadas)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 801 | 0.0535 | [-0.0160, 0.1230] | 0.1053 | 0.0990 | no concluyente | 0.0160 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 801 | 0.0127 | [-0.0688, 0.0942] | 0.7971 | 0.1160 | no concluyente | 0.6623 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 801 | -0.0264 | [-0.0905, 0.0376] | 0.3635 | 0.0912 | no concluyente | 0.2258 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 801 | 0.0310 | [-0.0589, 0.1208] | 0.5117 | 0.1279 | no concluyente | 0.2118 | con sesgo de supervivencia; no concluyente por diseño |

### Solo filas sin `close_only` (`usable_adj_only`, sin reajustar)

| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | perm. p | notas |
|---|---|---|---|---|---|---|---|---|
| pred_cs | 801 | 0.0257 | [-0.0521, 0.1034] | 0.4214 | 0.1107 | no concluyente | 0.1818 | con sesgo de supervivencia; no concluyente por diseño |
| momentum_12_1 | 801 | 0.0127 | [-0.0688, 0.0942] | 0.7971 | 0.1160 | no concluyente | 0.6623 | con sesgo de supervivencia; no concluyente por diseño |
| reversal_1m | 801 | -0.0260 | [-0.0903, 0.0383] | 0.3980 | 0.0916 | no concluyente | 0.2557 | con sesgo de supervivencia; no concluyente por diseño |
| low_vol_60 | 801 | 0.0299 | [-0.0601, 0.1199] | 0.5254 | 0.1281 | no concluyente | 0.2517 | con sesgo de supervivencia; no concluyente por diseño |

## Comparaciones confirmatorias

Ninguna: LightGBM es solo una prueba de interfaz y no es candidato (ADR 0038, 0046). Las filas de baselines de la tabla anterior se calculan sobre las mismas filas.

## Retorno absoluto (aparte): `pred_cs + media histórica expansiva` frente a la media

| pronóstico | RMSE | MAE | R² fuera de muestra frente a la media |
|---|---|---|---|
| composed_pred_abs | 0.17082 [0.15270, 0.18970] | 0.12188 | -0.0065 [-0.0294, 0.0104] |
| expanding_historical_mean | 0.17027 [0.15143, 0.18964] | 0.12120 |  [, ] |

- Equiponderada: sin información transversal: su pronóstico absoluto coincide con la media histórica expansiva; se distingue en CV-10 por retornos de cartera.
- Índice de precio: no evaluado: el interim no trae la serie del índice (docs/limitaciones.md).

## Qué no se puede concluir

- Con el MDE de este diseño, un RankIC por debajo del MDE no distingue señal de ruido, y el sesgo de supervivencia puede inflarlo; un valor positivo no es evidencia.
- Los folds comparten ciclo de mercado; N_eff es bajo. Ver `docs/limitaciones.md`.
