# CO-2: curva de horizontes con corrección por familia (Mercado Continuo líquido, solo precio)

**sesgo de supervivencia reforzado; costes = supuesto; descriptivo.** Investigación cuantitativa, no es una recomendación de inversión. Test final **no abierto**.

Interim `2a98502b6371a618`, commit `38fba9a5ac10143559f7a6996fc6a1d7413e4c2c`, configuración `e1d71aa699c095b1`. Candidato: `ridge_price` (las 8 features de precio, rejilla de alfa y configuración de MH-4) sobre el universo `continuo` (liquidez ≥ 1 M€/día, ADR 0053): **un hash nuevo por horizonte** porque cambia el universo (ADR 0050). Referencias: baja volatilidad 60, reversión 1m y momentum 12-1. Todas las señales sobre las **mismas filas** (las de test del Ridge).

## Presupuesto de hashes (ADR 0050)

| h | rol | hash | nuevo en CO-2 | hashes en el horizonte tras CO-2 | techo |
|---|---|---|---|---|---|
| 30 | exploratory | `78c732f613783a41` | sí | 2 | 4 |
| 90 | confirmatory | `10304a561acde575` | sí | 8 | 10 |
| 182 | exploratory | `62dd671f5004ac20` | sí | 2 | 4 |
| 365 | confirmatory | `b648bfd0f1dc04a2` | sí | 6 | 10 |

## Curva: RankIC por submuestras no solapadas, sin corregir y corregido

`p` = contraste principal de submuestras (ADR 0022). `p máx-t` = máximo-t conjunto entre los cuatro horizontes de la misma señal (corrección por familia, mes como unidad, bootstrap de bloques, error típico = el mayor entre el del bootstrap y el de las submuestras). `p Holm` = fallback pre-registrado. Una celda solo es hallazgo si `p máx-t < 0,05`, el horizonte es confirmatorio y el MDE ≤ 0,05; con estos MDE ninguna lo es por diseño.

| señal | h | rol | N_eff | RankIC medio | IC 95 % | p | p máx-t | p Holm | MDE | etiqueta |
|---|---|---|---|---|---|---|---|---|---|---|
| ridge_price | 30 | exploratory | 163 | 0.034 | [-0.012, 0.081] | 0.142 | 0.184 | 0.567 | 0.066 | no concluyente |
| ridge_price | 90 | confirmatory | 62 | 0.048 | [-0.031, 0.128] | 0.224 | 0.262 | 0.671 | 0.113 | no concluyente |
| ridge_price | 182 | exploratory | 30 | 0.064 | [-0.060, 0.187] | 0.368 | 0.456 | 0.736 | 0.175 | no concluyente |
| ridge_price | 365 | confirmatory | 13 | 0.073 | [-0.107, 0.254] | 0.407 | 0.577 | 0.736 | 0.252 | no concluyente |
| baja volatilidad 60 | 30 | exploratory | 163 | 0.030 | [-0.015, 0.076] | 0.129 | 0.294 | 0.517 | 0.065 | no concluyente |
| baja volatilidad 60 | 90 | confirmatory | 62 | 0.045 | [-0.033, 0.124] | 0.275 | 0.293 | 0.826 | 0.111 | no concluyente |
| baja volatilidad 60 | 182 | exploratory | 30 | 0.062 | [-0.052, 0.177] | 0.322 | 0.288 | 0.826 | 0.162 | no concluyente |
| baja volatilidad 60 | 365 | confirmatory | 13 | 0.089 | [-0.083, 0.261] | 0.276 | 0.374 | 0.826 | 0.240 | no concluyente |
| reversión 1m | 30 | exploratory | 163 | -0.008 | [-0.042, 0.027] | 0.630 | 0.727 | 1.000 | 0.049 | sin señal con potencia suficiente |
| reversión 1m | 90 | confirmatory | 62 | -0.019 | [-0.074, 0.036] | 0.306 | 0.558 | 1.000 | 0.079 | no concluyente |
| reversión 1m | 182 | exploratory | 30 | -0.049 | [-0.131, 0.032] | 0.272 | 0.406 | 1.000 | 0.116 | no concluyente |
| reversión 1m | 365 | confirmatory | 13 | -0.005 | [-0.146, 0.135] | 0.636 | 0.903 | 1.000 | 0.197 | no concluyente |
| momentum 12-1 | 30 | exploratory | 163 | 0.021 | [-0.021, 0.063] | 0.397 | 0.382 | 1.000 | 0.061 | no concluyente |
| momentum 12-1 | 90 | confirmatory | 62 | 0.007 | [-0.068, 0.082] | 0.879 | 0.991 | 1.000 | 0.107 | no concluyente |
| momentum 12-1 | 182 | exploratory | 30 | 0.005 | [-0.112, 0.121] | 0.900 | 0.972 | 1.000 | 0.166 | no concluyente |
| momentum 12-1 | 365 | confirmatory | 13 | -0.001 | [-0.163, 0.162] | 0.841 | 1.000 | 1.000 | 0.227 | no concluyente |

## Correlación entre horizontes del IC mensual y número efectivo de contrastes

| señal | h30 | h90 | h182 | h365 | contrastes efectivos (de 4) |
|---|---|---|---|---|---|
| ridge_price | `1.00; 0.61; 0.46; 0.33` | `0.61; 1.00; 0.73; 0.53` | `0.46; 0.73; 1.00; 0.73` | `0.33; 0.53; 0.73; 1.00` | 3.00 |
| baja volatilidad 60 | `1.00; 0.62; 0.51; 0.41` | `0.62; 1.00; 0.74; 0.58` | `0.51; 0.74; 1.00; 0.79` | `0.41; 0.58; 0.79; 1.00` | 3.00 |
| reversión 1m | `1.00; 0.55; 0.29; 0.19` | `0.55; 1.00; 0.54; 0.45` | `0.29; 0.54; 1.00; 0.73` | `0.19; 0.45; 0.73; 1.00` | 3.00 |
| momentum 12-1 | `1.00; 0.60; 0.44; 0.34` | `0.60; 1.00; 0.72; 0.51` | `0.44; 0.72; 1.00; 0.73` | `0.34; 0.51; 0.73; 1.00` | 3.00 |

Cada celda de correlación es la fila de ese horizonte (orden h30, h90, h182, h365).

## Cartera larga (tercil alto), tenencia = horizonte, neta de costes (supuesto)

Ventaja sobre la equiponderada del universo elegible con el mismo calendario (MH-3). `neta` = escenario `mid` (25 pb por lado); `epoch` y `today` = régimen de ITF.

| señal | h | n | ventaja bruta anual | t | neta epoch/mid | neta today/mid | rotación anual | break-even sin ITF (pb) |
|---|---|---|---|---|---|---|---|---|
| ridge_price | 30 | 163 | 2.8 % | 1.01 | 1.5 % | 1.0 % | 3.12 | 56 |
| ridge_price | 90 | 61 | 2.9 % | 1.03 | 2.3 % | 2.1 % | 1.64 | 119 |
| ridge_price | 182 | 29 | 0.7 % | 0.22 | 0.4 % | 0.3 % | 0.94 | 56 |
| ridge_price | 365 | 13 | 0.7 % | 0.20 | 0.5 % | 0.5 % | 0.54 | 102 |
| baja volatilidad 60 | 30 | 163 | 2.6 % | 1.04 | 1.8 % | 1.5 % | 2.23 | 81 |
| baja volatilidad 60 | 90 | 61 | 1.4 % | 0.51 | 0.8 % | 0.7 % | 1.39 | 70 |
| baja volatilidad 60 | 182 | 29 | 1.3 % | 0.41 | 1.1 % | 1.0 % | 0.67 | 165 |
| baja volatilidad 60 | 365 | 13 | 1.7 % | 0.56 | 1.6 % | 1.5 % | 0.40 | 391 |
| reversión 1m | 30 | 163 | -0.8 % | -0.33 | -4.3 % | -5.4 % | 7.31 | 0 |
| reversión 1m | 90 | 61 | 2.4 % | 1.17 | 1.1 % | 0.7 % | 2.86 | 50 |
| reversión 1m | 182 | 29 | 0.0 % | 0.01 | -0.6 % | -0.8 % | 1.48 | 1 |
| reversión 1m | 365 | 13 | -0.5 % | -0.27 | -0.8 % | -0.9 % | 0.71 | 0 |
| momentum 12-1 | 30 | 163 | 2.6 % | 1.04 | 1.5 % | 1.2 % | 2.57 | 66 |
| momentum 12-1 | 90 | 61 | 1.1 % | 0.38 | 0.5 % | 0.3 % | 1.51 | 51 |
| momentum 12-1 | 182 | 29 | -0.8 % | -0.22 | -1.2 % | -1.3 % | 1.07 | 0 |
| momentum 12-1 | 365 | 13 | -0.7 % | -0.20 | -0.9 % | -1.0 % | 0.70 | 0 |

## Consistencia con el IBEX (no es confirmación)

El IBEX (informe MH-4, ADR 0060) es un subconjunto del Continuo líquido: mismos precios, mismos años, mismo ciclo. La tabla solo dice si el signo y el orden de magnitud se mantienen al ampliar el universo; no suma evidencia independiente.

| señal | h | RankIC IBEX | RankIC Continuo | MDE IBEX | MDE Continuo | p máx-t IBEX | p máx-t Continuo |
|---|---|---|---|---|---|---|---|
| ridge_price | 30 | 0,019 | 0,034 | 0,071 | 0,066 | 0,775 | 0,184 |
| ridge_price | 90 | 0,046 | 0,048 | 0,124 | 0,113 | 0,392 | 0,262 |
| ridge_price | 182 | 0,047 | 0,064 | 0,188 | 0,175 | 0,698 | 0,456 |
| ridge_price | 365 | 0,056 | 0,073 | 0,300 | 0,252 | 0,839 | 0,577 |
| baja volatilidad 60 | 30 | 0,019 | 0,030 | 0,076 | 0,065 | 0,731 | 0,294 |
| baja volatilidad 60 | 90 | 0,030 | 0,045 | 0,128 | 0,111 | 0,638 | 0,293 |
| baja volatilidad 60 | 182 | 0,024 | 0,062 | 0,185 | 0,162 | 0,758 | 0,288 |
| baja volatilidad 60 | 365 | 0,049 | 0,089 | 0,285 | 0,240 | 0,831 | 0,374 |
| reversión 1m | 30 | -0,014 | -0,008 | 0,056 | 0,049 | 0,438 | 0,727 |
| reversión 1m | 90 | -0,026 | -0,019 | 0,092 | 0,079 | 0,414 | 0,558 |
| reversión 1m | 182 | -0,035 | -0,049 | 0,127 | 0,116 | 0,373 | 0,406 |
| reversión 1m | 365 | -0,009 | -0,005 | 0,235 | 0,197 | 0,875 | 0,903 |
| momentum 12-1 | 30 | 0,018 | 0,021 | 0,068 | 0,061 | 0,706 | 0,382 |
| momentum 12-1 | 90 | 0,013 | 0,007 | 0,116 | 0,107 | 0,955 | 0,991 |
| momentum 12-1 | 182 | 0,014 | 0,005 | 0,176 | 0,166 | 0,988 | 0,972 |
| momentum 12-1 | 365 | -0,017 | -0,001 | 0,256 | 0,227 | 0,971 | 1,000 |

## Tamaño del universo evaluado y peso del IBEX

Filas fuera de muestra (las de test del Ridge, comunes a las cuatro señales): empresas por fecha de decisión y parte que era miembro del IBEX en esa fecha.

| h | fechas de test | empresas por fecha (media) | mínimo | máximo | % filas miembro IBEX |
|---|---|---|---|---|---|
| 30 | 817 | 42,2 | 29 | 55 | 68,5 % |
| 90 | 801 | 42,2 | 29 | 55 | 68,6 % |
| 182 | 178 | 42,2 | 30 | 55 | 68,6 % |
| 365 | 166 | 42,1 | 30 | 55 | 68,7 % |

## Qué no se puede concluir

- El MDE de cada celda supera el efecto de interés (0,05) salvo contrastes pareados; un `p` grande es ausencia de evidencia, no de señal.
- h30 y h182 son **exploratorios** (ADR 0050): se entrenaron porque MH-2 los declara viables (≥ 10 ventanas) y la baja volatilidad conserva colchón de coste en MH-3 (a h182 el colchón es estrecho: ver break-even de la tabla de cartera, ADR 0060); no pueden decir "supera a la referencia".
- El máx-t usa 4 horizontes por señal (familia pre-registrada); las 4 señales y los costes no se corrigen entre sí. Con meses como unidad y ~190 meses, a h365 solo hay ~13 ventanas independientes: el máx-t es aproximado.
- sesgo de supervivencia reforzado: sin deslistadas sin precio; los cuatro horizontes comparten ciclo y datos, así que la curva no es evidencia independiente por horizonte.
- Costes y ITF son supuestos (ADR 0028, 0047).
