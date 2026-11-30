# Informe del corte vertical (CV-11)

**con sesgo de supervivencia. Potencia no concluyente por diseño (MDE de P1-0 > 0,05). Costes y liquidez = supuesto. Ninguna cifra de este informe es una recomendación de inversión.** Test final: **no abierto** (`experiments/test_access_log.csv`).

Reproducción: interim `868314d21ccc5158` (`build-interim-prices --yahoo-snapshot 2026-11-26 --bolsamania-snapshot 2026-11-28`), luego `build-dataset`, `train-eval`, `backtest` y `report-vertical-cut` con `uv run`. Código `cv11.1`.

## Lectura en una página

- **h90.** Ridge: RankIC 0.044 (IC 95 % [-0.04; 0.12], p 0.31), MDE 0.114 frente a un efecto de interés de 0,05: **no concluyente**. Alfa en el borde alto en 10 de 15 folds (≥ 1000 en 13). El exceso del tercil largo del Ridge sobre la equiponderada se explica en un R² de 0.83 por la inclinación a baja volatilidad (β 0.90); α residual neto -0.4 % anual [-2.5; 1.8]. Correlación media por fecha entre `pred_cs` y baja volatilidad 0.81. Features: 3 pares con |r| ≥ 0,8 y VIF máximo 11.2.
- **h365.** Ridge: RankIC 0.053 (IC 95 % [-0.15; 0.26], p 0.61), MDE 0.284 frente a un efecto de interés de 0,05: **no concluyente**. Alfa en el borde alto en 5 de 13 folds (≥ 1000 en 10). El exceso del tercil largo del Ridge sobre la equiponderada se explica en un R² de 0.71 por la inclinación a baja volatilidad (β 0.84); α residual neto -0.4 % anual [-3.6; 2.7]. Correlación media por fecha entre `pred_cs` y baja volatilidad 0.74. Features: 3 pares con |r| ≥ 0,8 y VIF máximo 11.3.
- **Cómo leerlo.** Un RankIC de +0,04 a +0,07 con IC que incluye cero, sesgo de supervivencia y MDE de 0,11 a 0,28 es compatible con ruido. El Sharpe de la cartera larga (0,5 a 0,6) es sobre todo exposición a baja volatilidad, no selección; la comparación con una equiponderada propia del Ridge lo infla (ver la sensibilidad).

## IBEX 35, h90

Dataset `7b01f60ebc6048dd`, N_eff = 62 submuestras no solapadas, 15 folds walk-forward, trials usados 4 de 6.

### RankIC de `pred_cs` frente a `y_cs` (contraste principal por submuestras no solapadas)

| candidato | fechas | RankIC medio | IC 95 % | p principal | MDE | p perm. (mediana) | etiqueta |
|---|---|---|---|---|---|---|---|
| Ridge (principal) | 801 | 0.0439 | [-0.036; 0.124] | 0.308 | 0.114 | 0.058 | no concluyente |
| Ridge, ablación `robust_z` | 801 | 0.0337 | [-0.044; 0.111] | 0.392 | 0.110 | 0.146 | no concluyente |
| Ridge, ablación `no_close_only` | 801 | 0.0441 | [-0.043; 0.131] | 0.335 | 0.124 | 0.072 | no concluyente |
| LightGBM (prueba de interfaz, hiperparámetros fijos) | 801 | 0.0535 | [-0.016; 0.123] | 0.105 | 0.099 | 0.016 | no concluyente |

Retorno absoluto compuesto (`pred_cs` + media histórica expansiva) frente a la media histórica, R² fuera de muestra:

| candidato | R² OOS [IC 95 %] |
|---|---|
| Ridge (principal) | 0.0007 [-0.0150; 0.0120] |
| Ridge, ablación `robust_z` | -0.0195 [-0.0599; 0.0084] |
| Ridge, ablación `no_close_only` | -0.0027 [-0.0195; 0.0097] |
| LightGBM (prueba de interfaz, hiperparámetros fijos) | -0.0065 [-0.0294; 0.0104] |

### Backtest (CV-10), tercil alto solo largos, rebalanceo mensual

| señal | Sharpe bruto (tercil alto largo) | Sharpe epoch medio [IC 95 %] | exceso anual neto sobre la equiponderada | Sharpe largo-corto bruto |
|---|---|---|---|---|
| Ridge (ridge_rank_8f) | 0.60 | 0.50 [0.03; 1.02] | 2.8 % | 0.08 |
| momentum 12-1 | 0.37 | 0.31 [-0.13; 0.82] | -1.2 % | -0.07 |
| reversión 1m | 0.29 | 0.13 [-0.34; 0.63] | -3.4 % | 0.04 |
| baja volatilidad 60 | 0.53 | 0.46 [0.00; 0.97] | 1.1 % | -0.03 |

### Pregunta 1: el alfa de Ridge cae en el borde de la rejilla

### h90: alfa elegido por fold

Rejilla fija: 0.01, 0.1, 1, 10, 100, 1000, 10000. Alfa elegido por fold: 0.01, 10000, 1000, 1000, 1000, 10, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000, 10000.
En el borde alto (10000): **10 de 15**; ≥ 1000: **13 de 15**; en el borde bajo: 1.

RankIC medio de validación interna por alfa (media de folds; **solo datos de train**):

| 0.01 | 0.1 | 1 | 10 | 100 | 1000 | 10000 |
|---|---|---|---|---|---|---|
| 0.0424 | 0.0424 | 0.0424 | 0.0427 | 0.0443 | 0.0480 | 0.0499 |

Amplitud de la curva por fold (máx − mín): mediana 0.0099, máxima 0.0158. Curvas monótonas crecientes en alfa: 2 de 15.
Dirección de los coeficientes: coseno mediano entre folds 0.91 (mínimo 0.56); norma mediana 0.0091.

| feature | coef. mediano | % folds con el mismo signo |
|---|---|---|
| ret_21d_rank | +0.00120 | 67 % |
| ret_63d_rank | +0.00204 | 100 % |
| ret_126d_rank | +0.00179 | 100 % |
| momentum_12_1_rank | +0.00236 | 100 % |
| vol_20_rank | -0.00490 | 100 % |
| vol_60_rank | -0.00578 | 100 % |
| dist_ma_50_rank | +0.00248 | 100 % |
| dist_ma_200_rank | +0.00139 | 67 % |

### Pregunta 2: exposición frente a selección (descomposición del tercil alto largo del Ridge)

**Conjunto común** (las cuatro señales no nulas; una sola equiponderada):

Run de origen: `cv8_ibex35_h90_main_cbf2ad54e8e16242`. 184 rebalanceos mensuales (2008-04-11 a 2023-07-07); conjunto de filas: común (las cuatro señales no nulas); bootstrap circular de bloques de 3 meses, 2000 réplicas. **con sesgo de supervivencia; costes = supuesto.**

Relación entre señales: correlación de rangos entre `pred_cs` y `low_vol_60` por fecha, media 0.81; solape del tercil alto 0.76 (al azar: 0.33).

| | bruto | neto (epoch, coste medio) |
|---|---|---|
| Sharpe tercil alto Ridge | 0.57 | 0.47 |
| Sharpe equiponderada de Ridge | 0.33 | 0.32 |
| Sharpe tercil alto baja volatilidad | 0.55 | 0.48 |
| Sharpe Ridge − Sharpe equiponderada [IC 95 %] | 0.24 [0.04; 0.47] | 0.15 [-0.05; 0.37] |
| Exceso anual Ridge − equiponderada | 2.2 % | 0.6 % |
| Sharpe del exceso (IR) [IC 95 %] | 0.21 [-0.23; 0.68] | 0.06 [-0.38; 0.54] |
| Exceso anual baja volatilidad − equiponderada | 2.2 % | 1.1 % |
| β del exceso de Ridge sobre el de baja volatilidad [IC 95 %] | 0.90 [0.82; 0.96] | 0.90 [0.82; 0.96] |
| R² de esa regresión | 0.83 | 0.83 |
| Parte del exceso explicada por la inclinación a baja volatilidad (anual) | 2.0 % | 1.0 % |
| α anual (selección residual) [IC 95 %] | 0.3 % [-1.8; 2.3] | -0.4 % [-2.5; 1.8] |
| β del tercil alto frente a la equiponderada [IC 95 %] | 0.66 [0.60; 0.72] | 0.67 [0.60; 0.72] |

**Sensibilidad: conjunto propio de cada señal** (es el de CV-10; el Ridge cubre filas de warm-up que las baselines dejan nulas, y eso rebaja su equiponderada de referencia):

Run de origen: `cv8_ibex35_h90_main_cbf2ad54e8e16242`. 184 rebalanceos mensuales (2008-04-11 a 2023-07-07); conjunto de filas: propio de cada señal; bootstrap circular de bloques de 3 meses, 2000 réplicas. **con sesgo de supervivencia; costes = supuesto.**

Relación entre señales: correlación de rangos entre `pred_cs` y `low_vol_60` por fecha, media 0.81; solape del tercil alto 0.76 (al azar: 0.33).

| | bruto | neto (epoch, coste medio) |
|---|---|---|
| Sharpe tercil alto Ridge | 0.60 | 0.50 |
| Sharpe equiponderada de Ridge | 0.26 | 0.25 |
| Sharpe tercil alto baja volatilidad | 0.53 | 0.46 |
| Sharpe Ridge − Sharpe equiponderada [IC 95 %] | 0.34 [0.15; 0.56] | 0.25 [0.06; 0.47] |
| Exceso anual Ridge − equiponderada | 4.2 % | 2.8 % |
| Sharpe del exceso (IR) [IC 95 %] | 0.40 [-0.04; 0.90] | 0.26 [-0.18; 0.76] |
| Exceso anual baja volatilidad − equiponderada | 3.4 % | 2.4 % |
| β del exceso de Ridge sobre el de baja volatilidad [IC 95 %] | 0.85 [0.79; 0.90] | 0.85 [0.79; 0.90] |
| R² de esa regresión | 0.85 | 0.85 |
| Parte del exceso explicada por la inclinación a baja volatilidad (anual) | 2.9 % | 2.0 % |
| α anual (selección residual) [IC 95 %] | 1.3 % [-0.5; 3.2] | 0.8 % [-1.1; 2.7] |
| β del tercil alto frente a la equiponderada [IC 95 %] | 0.67 [0.61; 0.72] | 0.67 [0.61; 0.72] |

### Pregunta 3: colinealidad de las 8 features

Filas (completas) 36036; fechas 1353. Matriz **agrupada** (Pearson sobre rangos por fecha = Spearman agrupado):

| | ret_21d | ret_63d | ret_126d | momentum_12_1 | vol_20 | vol_60 | dist_ma_50 | dist_ma_200 |
|---|---|---|---|---|---|---|---|---|
| **ret_21d** | +1.00 | +0.52 | +0.37 | +0.03 | -0.03 | -0.04 | +0.84 | +0.47 |
| **ret_63d** | +0.52 | +1.00 | +0.66 | +0.33 | -0.07 | -0.07 | +0.72 | +0.77 |
| **ret_126d** | +0.37 | +0.66 | +1.00 | +0.59 | -0.10 | -0.11 | +0.50 | +0.91 |
| **momentum_12_1** | +0.03 | +0.33 | +0.59 | +1.00 | -0.12 | -0.14 | +0.15 | +0.62 |
| **vol_20** | -0.03 | -0.07 | -0.10 | -0.12 | +1.00 | +0.81 | -0.05 | -0.12 |
| **vol_60** | -0.04 | -0.07 | -0.11 | -0.14 | +0.81 | +1.00 | -0.05 | -0.13 |
| **dist_ma_50** | +0.84 | +0.72 | +0.50 | +0.15 | -0.05 | -0.05 | +1.00 | +0.63 |
| **dist_ma_200** | +0.47 | +0.77 | +0.91 | +0.62 | -0.12 | -0.13 | +0.63 | +1.00 |

Media por fecha de la correlación transversal entre rangos:

| | ret_21d | ret_63d | ret_126d | momentum_12_1 | vol_20 | vol_60 | dist_ma_50 | dist_ma_200 |
|---|---|---|---|---|---|---|---|---|
| **ret_21d** | +1.00 | +0.52 | +0.36 | +0.03 | -0.02 | -0.04 | +0.84 | +0.47 |
| **ret_63d** | +0.52 | +1.00 | +0.66 | +0.33 | -0.07 | -0.07 | +0.72 | +0.77 |
| **ret_126d** | +0.36 | +0.66 | +1.00 | +0.58 | -0.10 | -0.12 | +0.50 | +0.91 |
| **momentum_12_1** | +0.03 | +0.33 | +0.58 | +1.00 | -0.13 | -0.15 | +0.15 | +0.62 |
| **vol_20** | -0.02 | -0.07 | -0.10 | -0.13 | +1.00 | +0.81 | -0.04 | -0.12 |
| **vol_60** | -0.04 | -0.07 | -0.12 | -0.15 | +0.81 | +1.00 | -0.05 | -0.13 |
| **dist_ma_50** | +0.84 | +0.72 | +0.50 | +0.15 | -0.04 | -0.05 | +1.00 | +0.63 |
| **dist_ma_200** | +0.47 | +0.77 | +0.91 | +0.62 | -0.12 | -0.13 | +0.63 | +1.00 |

- Pares con |r| ≥ 0,8: ret_126d–dist_ma_200 +0.91; ret_21d–dist_ma_50 +0.84; vol_20–vol_60 +0.81.
- VIF: ret_21d 3.7, ret_63d 3.4, ret_126d 6.3, momentum_12_1 2.0, vol_20 3.0, vol_60 3.0, dist_ma_50 5.7, dist_ma_200 11.2.
- Número de condición (√ del cociente de autovalores): 8.0. Varianza por componente principal: 48 %, 23 %, 16 %, 5 %, 4 %, 2 %, 1 %, 1 %.

## IBEX 35, h365

Dataset `3430092250d7d812`, N_eff = 13 submuestras no solapadas, 13 folds walk-forward, trials usados 2 de 6.

### RankIC de `pred_cs` frente a `y_cs` (contraste principal por submuestras no solapadas)

| candidato | fechas | RankIC medio | IC 95 % | p principal | MDE | p perm. (mediana) | etiqueta |
|---|---|---|---|---|---|---|---|
| Ridge (principal) | 166 | 0.0532 | [-0.150; 0.257] | 0.608 | 0.284 | 0.302 | no concluyente |
| LightGBM (prueba de interfaz, hiperparámetros fijos) | 166 | 0.0726 | [-0.094; 0.239] | 0.404 | 0.233 | 0.186 | no concluyente |

Retorno absoluto compuesto (`pred_cs` + media histórica expansiva) frente a la media histórica, R² fuera de muestra:

| candidato | R² OOS [IC 95 %] |
|---|---|
| Ridge (principal) | -0.0047 [-0.0373; 0.0356] |
| LightGBM (prueba de interfaz, hiperparámetros fijos) | -0.0073 [-0.0510; 0.0470] |

### Backtest (CV-10), tercil alto solo largos, rebalanceo mensual

| señal | Sharpe bruto (tercil alto largo) | Sharpe epoch medio [IC 95 %] | exceso anual neto sobre la equiponderada | Sharpe largo-corto bruto |
|---|---|---|---|---|
| Ridge (ridge_rank_8f) | 0.63 | 0.53 [0.04; 1.05] | 0.2 % | 0.00 |
| momentum 12-1 | 0.52 | 0.45 [-0.02; 0.99] | -1.0 % | 0.02 |
| reversión 1m | 0.35 | 0.18 [-0.39; 0.76] | -4.4 % | -0.14 |
| baja volatilidad 60 | 0.62 | 0.55 [0.03; 1.11] | 0.4 % | 0.01 |

### Pregunta 1: el alfa de Ridge cae en el borde de la rejilla

### h365: alfa elegido por fold

Rejilla fija: 0.01, 0.1, 1, 10, 100, 1000, 10000. Alfa elegido por fold: 0.01, 10000, 10000, 10000, 100, 100, 10000, 1000, 1000, 10000, 1000, 1000, 1000.
En el borde alto (10000): **5 de 13**; ≥ 1000: **10 de 13**; en el borde bajo: 1.

RankIC medio de validación interna por alfa (media de folds; **solo datos de train**):

| 0.01 | 0.1 | 1 | 10 | 100 | 1000 | 10000 |
|---|---|---|---|---|---|---|
| 0.0410 | 0.0401 | 0.0363 | 0.0379 | 0.0533 | 0.0609 | 0.0606 |

Amplitud de la curva por fold (máx − mín): mediana 0.0347, máxima 0.0974. Curvas monótonas crecientes en alfa: 1 de 13.
Dirección de los coeficientes: coseno mediano entre folds 0.95 (mínimo 0.79); norma mediana 0.0349.

| feature | coef. mediano | % folds con el mismo signo |
|---|---|---|
| ret_21d_rank | +0.00197 | 92 % |
| ret_63d_rank | +0.00615 | 92 % |
| ret_126d_rank | +0.00583 | 92 % |
| momentum_12_1_rank | +0.00702 | 100 % |
| vol_20_rank | -0.01918 | 100 % |
| vol_60_rank | -0.02125 | 100 % |
| dist_ma_50_rank | +0.00779 | 100 % |
| dist_ma_200_rank | +0.00804 | 100 % |

### Pregunta 2: exposición frente a selección (descomposición del tercil alto largo del Ridge)

**Conjunto común** (las cuatro señales no nulas; una sola equiponderada):

Run de origen: `cv8_ibex35_h365_main_d9d83615659b1325`. 165 rebalanceos mensuales (2009-01-30 a 2022-09-30); conjunto de filas: común (las cuatro señales no nulas); bootstrap circular de bloques de 3 meses, 2000 réplicas. **con sesgo de supervivencia; costes = supuesto.**

Relación entre señales: correlación de rangos entre `pred_cs` y `low_vol_60` por fecha, media 0.74; solape del tercil alto 0.70 (al azar: 0.33).

| | bruto | neto (epoch, coste medio) |
|---|---|---|
| Sharpe tercil alto Ridge | 0.68 | 0.57 |
| Sharpe equiponderada de Ridge | 0.44 | 0.43 |
| Sharpe tercil alto baja volatilidad | 0.61 | 0.54 |
| Sharpe Ridge − Sharpe equiponderada [IC 95 %] | 0.25 [-0.01; 0.51] | 0.14 [-0.13; 0.41] |
| Exceso anual Ridge − equiponderada | 1.3 % | -0.2 % |
| Sharpe del exceso (IR) [IC 95 %] | 0.13 [-0.44; 0.71] | -0.02 [-0.59; 0.56] |
| Exceso anual baja volatilidad − equiponderada | 1.2 % | 0.2 % |
| β del exceso de Ridge sobre el de baja volatilidad [IC 95 %] | 0.84 [0.75; 0.93] | 0.84 [0.75; 0.93] |
| R² de esa regresión | 0.71 | 0.71 |
| Parte del exceso explicada por la inclinación a baja volatilidad (anual) | 1.0 % | 0.2 % |
| α anual (selección residual) [IC 95 %] | 0.3 % [-2.8; 3.4] | -0.4 % [-3.6; 2.7] |
| β del tercil alto frente a la equiponderada [IC 95 %] | 0.65 [0.59; 0.71] | 0.65 [0.59; 0.71] |

**Sensibilidad: conjunto propio de cada señal** (es el de CV-10; el Ridge cubre filas de warm-up que las baselines dejan nulas, y eso rebaja su equiponderada de referencia):

Run de origen: `cv8_ibex35_h365_main_d9d83615659b1325`. 165 rebalanceos mensuales (2009-01-30 a 2022-09-30); conjunto de filas: propio de cada señal; bootstrap circular de bloques de 3 meses, 2000 réplicas. **con sesgo de supervivencia; costes = supuesto.**

Relación entre señales: correlación de rangos entre `pred_cs` y `low_vol_60` por fecha, media 0.74; solape del tercil alto 0.69 (al azar: 0.33).

| | bruto | neto (epoch, coste medio) |
|---|---|---|
| Sharpe tercil alto Ridge | 0.63 | 0.53 |
| Sharpe equiponderada de Ridge | 0.39 | 0.38 |
| Sharpe tercil alto baja volatilidad | 0.62 | 0.55 |
| Sharpe Ridge − Sharpe equiponderada [IC 95 %] | 0.24 [0.00; 0.49] | 0.15 [-0.10; 0.39] |
| Exceso anual Ridge − equiponderada | 1.6 % | 0.2 % |
| Sharpe del exceso (IR) [IC 95 %] | 0.16 [-0.38; 0.75] | 0.02 [-0.52; 0.60] |
| Exceso anual baja volatilidad − equiponderada | 2.2 % | 1.2 % |
| β del exceso de Ridge sobre el de baja volatilidad [IC 95 %] | 0.81 [0.73; 0.89] | 0.81 [0.72; 0.89] |
| R² de esa regresión | 0.73 | 0.73 |
| Parte del exceso explicada por la inclinación a baja volatilidad (anual) | 1.8 % | 1.0 % |
| α anual (selección residual) [IC 95 %] | -0.2 % [-3.0; 2.8] | -0.8 % [-3.7; 2.2] |
| β del tercil alto frente a la equiponderada [IC 95 %] | 0.66 [0.60; 0.72] | 0.66 [0.60; 0.72] |

### Pregunta 3: colinealidad de las 8 features

Filas (completas) 8311; fechas 312. Matriz **agrupada** (Pearson sobre rangos por fecha = Spearman agrupado):

| | ret_21d | ret_63d | ret_126d | momentum_12_1 | vol_20 | vol_60 | dist_ma_50 | dist_ma_200 |
|---|---|---|---|---|---|---|---|---|
| **ret_21d** | +1.00 | +0.52 | +0.37 | +0.04 | -0.02 | -0.03 | +0.84 | +0.47 |
| **ret_63d** | +0.52 | +1.00 | +0.66 | +0.34 | -0.08 | -0.07 | +0.72 | +0.77 |
| **ret_126d** | +0.37 | +0.66 | +1.00 | +0.59 | -0.10 | -0.12 | +0.51 | +0.91 |
| **momentum_12_1** | +0.04 | +0.34 | +0.59 | +1.00 | -0.13 | -0.14 | +0.16 | +0.63 |
| **vol_20** | -0.02 | -0.08 | -0.10 | -0.13 | +1.00 | +0.81 | -0.06 | -0.12 |
| **vol_60** | -0.03 | -0.07 | -0.12 | -0.14 | +0.81 | +1.00 | -0.07 | -0.14 |
| **dist_ma_50** | +0.84 | +0.72 | +0.51 | +0.16 | -0.06 | -0.07 | +1.00 | +0.64 |
| **dist_ma_200** | +0.47 | +0.77 | +0.91 | +0.63 | -0.12 | -0.14 | +0.64 | +1.00 |

Media por fecha de la correlación transversal entre rangos:

| | ret_21d | ret_63d | ret_126d | momentum_12_1 | vol_20 | vol_60 | dist_ma_50 | dist_ma_200 |
|---|---|---|---|---|---|---|---|---|
| **ret_21d** | +1.00 | +0.52 | +0.36 | +0.04 | -0.01 | -0.03 | +0.84 | +0.47 |
| **ret_63d** | +0.52 | +1.00 | +0.66 | +0.34 | -0.07 | -0.07 | +0.72 | +0.77 |
| **ret_126d** | +0.36 | +0.66 | +1.00 | +0.58 | -0.10 | -0.12 | +0.50 | +0.91 |
| **momentum_12_1** | +0.04 | +0.34 | +0.58 | +1.00 | -0.13 | -0.15 | +0.16 | +0.62 |
| **vol_20** | -0.01 | -0.07 | -0.10 | -0.13 | +1.00 | +0.81 | -0.05 | -0.12 |
| **vol_60** | -0.03 | -0.07 | -0.12 | -0.15 | +0.81 | +1.00 | -0.07 | -0.14 |
| **dist_ma_50** | +0.84 | +0.72 | +0.50 | +0.16 | -0.05 | -0.07 | +1.00 | +0.63 |
| **dist_ma_200** | +0.47 | +0.77 | +0.91 | +0.62 | -0.12 | -0.14 | +0.63 | +1.00 |

- Pares con |r| ≥ 0,8: ret_126d–dist_ma_200 +0.91; ret_21d–dist_ma_50 +0.84; vol_20–vol_60 +0.81.
- VIF: ret_21d 3.7, ret_63d 3.3, ret_126d 6.4, momentum_12_1 2.0, vol_20 2.9, vol_60 3.0, dist_ma_50 5.7, dist_ma_200 11.3.
- Número de condición (√ del cociente de autovalores): 8.0. Varianza por componente principal: 48 %, 23 %, 16 %, 5 %, 4 %, 2 %, 1 %, 1 %.

## Archivo de predicciones (paper trading, CV-4)

Fechas de decisión archivadas: **1** (2026-11-27 a 2026-11-27); filas: **212**; estados: {'pending': 212}; modelos: baseline_expanding_mean_market, baseline_low_vol_60, baseline_momentum_12_1, baseline_reversal_1m.
Filas por fecha y horizonte: [{'decision_date': datetime.date(2026, 11, 27), 'horizon_days': 365, 'rows': 106}, {'decision_date': datetime.date(2026, 11, 27), 'horizon_days': 90, 'rows': 106}].
Maduradas a 2026-11-29: **n/d** (el primer h90 madura a partir de 90 días naturales desde la entrada, la primera semana de marzo de 2027; el primer h365, a finales de noviembre de 2027).

## Lo aprendido sobre calidad de datos (interim de precios)

Del informe de calidad del interim `868314d21ccc5158` (`quality_report.md`): {'rows': 295349, 'companies': 60, 'rows_by_price_quality': {'adj_only': 275705, 'close_only': 16262, 'split_only': 3382}, 'rows_by_source': {'bolsamania': 16262, 'yahoo': 279087}, 'companies_by_price_quality': {'adj_only': 49, 'close_only': 11, 'split_only': 8}, 'unexplained_jumps': 103, 'unexplained_jumps_by_kind': {'adj_ratio_step': 8, 'close_jump': 95}, 'companies_with_gaps_gt7d': 1, 'gaps_gt7d': 14, 'events_by_kind_class': [{'kind': 'adj_ratio_step', 'classification': 'dividend', 'n': 1708}, {'kind': 'adj_ratio_step', 'classification': 'undeclared', 'n': 8}, {'kind': 'close_jump', 'classification': 'declared', 'n': 2}, {'kind': 'close_jump', 'classification': 'unclassified', 'n': 95}, {'kind': 'dividend', 'classification': 'dividend', 'n': 1770}, {'kind': 'split', 'classification': 'declared', 'n': 37}], 'open_bar_dropped': 0, 'empty_rows_dropped': 47, 'adj_close_invalidated': 3382, 'bolsamania_rows_dropped_company_in_yahoo': 16379, 'bolsamania_companies_used': 11}.

- `close_only` (Bolsamanía): 11 empresas, 16.262 filas sin ajuste por dividendos y sin volumen; el backtest las deja pasar el filtro de liquidez (no filtrables, 9,5 % de las filas) y la ablación `no_close_only` mide su efecto.
- 95 saltos de cierre sin clasificar y 8 escalones de `adj_close/close` sin declarar siguen abiertos en `data/reference/price_jump_review.csv`; no se han resuelto en el corte vertical.
- Yahoo reescala el histórico al añadir dividendos: el hash de instantánea va en cada predicción archivada; sin él el paper trading no sería auditable.

## Pendientes declarados (no se han resuelto aquí)

- Verificación de los hashes en el PC de Enrique y en Windows (el PC no tiene el raw de Yahoo).
- ITF (0,2 % desde 2021-01-16) confirmado solo en fuentes secundarias; etiquetado "parcial".
- Sin composición histórica del Continuo ni acciones en circulación; sin índice de precio en el interim (la comparación contra el índice no se evalúa).

## Lo que no se puede concluir

- Ningún RankIC es distinguible de cero: los IC al 95 % de todos los candidatos incluyen cero y el MDE (h90 0,114; h365 0,233 a 0,284) es mayor que el efecto de interés (0,05).
- Con N_eff = 62 (h90) y 13 (h365), una diferencia de 0,03 a 0,05 de RankIC entre candidatos no es evidencia de nada.
- Las carteras del backtest son descriptivas: sin corrección por multiplicidad (4 señales × 6 carteras × 6 escenarios), con sesgo de supervivencia y con costes supuestos.
- El LightGBM de CV-9 es una prueba de interfaz con hiperparámetros fijos; no es un candidato evaluado.
- Los diagnósticos de este informe (alfa, descomposición, correlaciones) son lecturas de runs ya hechos; no seleccionan nada.

## Lo que el archivo de predicciones aportará y cuándo

Es la única evidencia fuera de muestra y sin sesgo de supervivencia que el proyecto acumulará: cada lunes entra una fecha de decisión con las tres baselines y el componente de mercado (hoy no hay Ridge ni LightGBM archivados). Con una decisión semanal, a h90 se solapan ~13 fechas por ventana; las primeras etiquetas maduras llegan en marzo de 2027, y no habrá más de 4 a 5 observaciones independientes por horizonte durante el primer año. El MDE de ese archivo seguirá siendo > 0,05 durante años: sirve para detectar roturas groseras, no para confirmar un RankIC de 0,05.

## Lectura de las tres preguntas abiertas

**1. Alfa en el borde de la rejilla.** Hecho medido (solo train): en h90 el alfa fue 10.000 en 10 de 15 folds y ≥ 1000 en 13; en h365, 10.000 en 5 de 13 y ≥ 1000 en 10. La curva interna de RankIC apenas se mueve (amplitud mediana por fold 0,010 en h90; media entre folds 0,042 con α ≤ 1 y 0,050 con α = 10.000); solo 2 de 15 curvas son monótonas, así que el borde no es una tendencia clara sino una meseta. Los coeficientes son estables (coseno mediano entre folds 0,91 en h90 y 0,95 en h365; signo constante en 6 de 8 features en h90): positivos en tendencia (`ret_63d`, `ret_126d`, `momentum_12_1`, `dist_ma_*`) y negativos en volatilidad (`vol_20`, `vol_60`). Interpretación (razonamiento, no medición): el RankIC no depende de la escala, y con α muy grande el Ridge converge a una combinación proporcional a la covarianza univariante de cada feature con `y_cs`, es decir, un compuesto fijo de "tendencia alta, volatilidad baja". Por eso la predicción de **nivel** queda aplastada hacia la constante (R² del retorno absoluto compuesto 0,0007 en h90 y −0,005 en h365, indistinguible de la media histórica) mientras el **orden** transversal sobrevive. No es un error de código; es que 8 features colineales con N_eff = 62 no soportan pesos ajustados. Ampliar la rejilla (10⁵, 10⁶) sería un hash nuevo y su ganancia esperada es de milésimas (la curva sube 0,002 entre 10³ y 10⁴).

**2. Exposición frente a selección.** Medido sobre el conjunto común de filas (las cuatro señales no nulas): h90, neto epoch/coste medio, Sharpe tercil alto Ridge 0,47 frente a 0,32 de la equiponderada y 0,48 de baja volatilidad; exceso de Ridge sobre la equiponderada 0,6 % anual; el exceso se explica con R² 0,83 por el exceso de baja volatilidad (β 0,90); α residual −0,4 % anual [−2,5; 1,8]. La correlación de rangos entre `pred_cs` y baja volatilidad es 0,81 por fecha y el tercil alto solapa 76 % (33 % al azar). En h365: R² 0,71, β 0,84, α −0,4 % [−3,6; 2,7]. **Conclusión: la ventaja del largo es exposición a baja volatilidad, no selección propia del Ridge.** Además, el 0,60 contra 0,26 de CV-10 mezclaba dos cosas: la equiponderada de referencia del Ridge incluye filas de warm-up que las baselines dejan en blanco; con el conjunto común la brecha bruta baja de 0,34 a 0,24 y la neta pierde significación (0,15 [−0,05; 0,37]).

**3. Colinealidad.** Tres pares con |r| ≥ 0,8 (`ret_126d`–`dist_ma_200` 0,91, `ret_21d`–`dist_ma_50` 0,84, `vol_20`–`vol_60` 0,81), VIF máximo 11,2 (`dist_ma_200`), y tres componentes principales explican el 87 % de la varianza. Las 8 features son en la práctica 3 factores (tendencia, reversión corta, volatilidad).

## Propuesta para el go/no-go 2 (decisión de Enrique)

**Lo que el corte vertical demuestra.** El pipeline es técnicamente correcto (reproducible a 1e-15, tests de fuga, hash de datos, test final sin abrir, paper trading en marcha). No demuestra señal: RankIC +0,04 a +0,07 con IC que incluye cero en h90 y h365, para Ridge y para LightGBM de prueba, y la parte del backtest que parecía selección es baja volatilidad. Con sesgo de supervivencia y MDE de 0,11 (h90) a 0,28 (h365), esto es lo que se esperaba en el go/no-go 1: **la fase no podía confirmar ni refutar un RankIC de 0,05**, y sigue sin poder. Lo único nuevo es que sabemos que lo que el modelo captura es un factor conocido.

**Matiz que conviene que Enrique tenga presente.** Añadir fundamentales (value, calidad) añade variables, no observaciones independientes: el MDE depende de N_eff y de la dispersión del RankIC, no del número de features. Con el mismo universo y años, el MDE seguirá en ~0,11 a h90. Subir la potencia exige más N_eff (más años, más mercados con ciclos distintos, o un horizonte más corto), no más features.

| Opción | Qué es | Evidencia a favor | Evidencia en contra | Coste | Reversible |
|---|---|---|---|---|---|
| **A. Parar la investigación de señal y quedarse con el archivo** | Se deja el paper trading semanal (coste casi nulo), se congela el código y se vuelve a decidir cuando haya etiquetas maduras (primeras h90 en marzo de 2027) | El único dato fuera de muestra y sin sesgo de supervivencia es el archivo; hoy no hay señal medible | No avanza nada en ~6 meses; el archivo solo guarda baselines, no Ridge ni LightGBM | Mínimo | Sí |
| **B. Fundamentales de CNMV como bloque (plan ADR 0027)** | Extracción semestral, `available_at`, value y calidad, y reentrenar | Es la única vía que añade información no derivada del precio; la señal de precio ya es baja volatilidad | MDE no baja (mismo N_eff); fundamentales semestrales sin acciones en circulación (valoraciones apagadas hasta verificar 10 cierres) y con `available_at` estimado; es el bloque más caro | Alto (presupuesto de horas sin fijar) | Parcial |
| **C. Ampliar el universo (Continuo, luego F2)** | Más nombres y años | Continuo: MDE 0,081 (h90) y 0,188 (h365) medidos en P1-0, menor que IBEX | Sigue > 0,05; sin composición histórica del Continuo (más sesgo de supervivencia); F2 comparte ciclo con F1 y no cuenta como evidencia independiente | Medio | Sí |
| **D. Cambiar el horizonte o el objetivo** | Probar h21 o h30, con más fechas independientes | Estimación por escala 1/√N_eff (no medida): MDE ~0,07 a h30 | Cambia el objetivo del proyecto (90 y 365 los fijó Enrique), sigue > 0,05 y la señal de precio a ese plazo suele ser reversión de corto, sensible a costes | Medio | No (cambia ADR 0029 y 0030) |

**Mi recomendación:** **A ahora y B solo con un presupuesto de horas fijado por Enrique** (el go/no-go 2 no debería decidirse sin él; sigue en `null`). Razón: ninguna de las otras opciones lleva el MDE por debajo de 0,05 con los datos gratuitos disponibles, así que invertir más en señal sin una condición de parada es el riesgo humano nº 1 del plan (interpretar un +0,05 como señal). Si Enrique quiere seguir invirtiendo, B antes que C, y con la regla de que cualquier resultado se lea contra baja volatilidad (el candidato debe batirla, no la equiponderada). D no la recomiendo sin cambiar antes el ADR de objetivo.

**Condiciones que propongo si se sigue:** (1) fijar `hours_budget_after_p1_0`; (2) declarar a priori que se compara contra baja volatilidad 60 y no contra la equiponderada; (3) no gastar más de los 2 trials restantes por horizonte antes de ver una segunda lectura; (4) el test final sigue sin abrirse hasta tener un candidato que supere a baja volatilidad en el walk-forward; (5) archivar Ridge/LightGBM hacia delante junto a las baselines para que el archivo pueda distinguirlos.

**No verificado:** la estimación de MDE de la opción D (escala 1/√N_eff, sin medir); que Yahoo siga respondiendo desde el cloud cada martes; el ITF fuera de fuentes secundarias; la reproducción de los hashes en el PC de Enrique y en Windows.
