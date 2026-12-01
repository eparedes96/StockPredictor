# MH-4: curva de horizontes con corrección por familia (IBEX, solo precio)

**con sesgo de supervivencia; costes = supuesto; descriptivo.** Investigación cuantitativa, no es una recomendación de inversión. Test final **no abierto**.

Interim `143fa5ab0f3395d1`, commit `cff35e1cc87c6fe6af9609ac41945dd9215c91a8`, configuración `1006089b1a601bc7`. Candidato: `ridge_price` (las 8 features de precio, hash de FS-5 a h90 y h365; hash propio a h30 y h182). Referencias: baja volatilidad 60, reversión 1m y momentum 12-1. Todas las señales sobre las **mismas filas** (las de test del Ridge).

## Presupuesto de hashes (ADR 0050)

| h | rol | hash | nuevo en MH-4 | hashes en el horizonte tras MH-4 | techo |
|---|---|---|---|---|---|
| 30 | exploratory | `27dd2efdf3c5129b` | no | 1 | 4 |
| 90 | confirmatory | `decf16351a335557` | no | 7 | 10 |
| 182 | exploratory | `18dcee74d0156a57` | no | 1 | 4 |
| 365 | confirmatory | `6c28ae57aa840d8d` | no | 5 | 10 |

## Curva: RankIC por submuestras no solapadas, sin corregir y corregido

`p` = contraste principal de submuestras (ADR 0022). `p máx-t` = máximo-t conjunto entre los cuatro horizontes de la misma señal (corrección por familia, mes como unidad, bootstrap de bloques, error típico = el mayor entre el del bootstrap y el de las submuestras). `p Holm` = fallback pre-registrado. Una celda solo es hallazgo si `p máx-t < 0,05`, el horizonte es confirmatorio y el MDE ≤ 0,05; con estos MDE ninguna lo es por diseño.

| señal | h | rol | N_eff | RankIC medio | IC 95 % | p | p máx-t | p Holm | MDE | etiqueta |
|---|---|---|---|---|---|---|---|---|---|---|
| ridge_price | 30 | exploratory | 163 | 0.019 | [-0.031, 0.069] | 0.345 | 0.775 | 1.000 | 0.071 | no concluyente |
| ridge_price | 90 | confirmatory | 62 | 0.046 | [-0.042, 0.133] | 0.287 | 0.392 | 1.000 | 0.124 | no concluyente |
| ridge_price | 182 | exploratory | 30 | 0.047 | [-0.086, 0.180] | 0.480 | 0.698 | 1.000 | 0.188 | no concluyente |
| ridge_price | 365 | confirmatory | 13 | 0.056 | [-0.158, 0.271] | 0.651 | 0.839 | 1.000 | 0.300 | no concluyente |
| baja volatilidad 60 | 30 | exploratory | 163 | 0.019 | [-0.034, 0.073] | 0.426 | 0.731 | 1.000 | 0.076 | no concluyente |
| baja volatilidad 60 | 90 | confirmatory | 62 | 0.030 | [-0.060, 0.120] | 0.525 | 0.638 | 1.000 | 0.128 | no concluyente |
| baja volatilidad 60 | 182 | exploratory | 30 | 0.024 | [-0.107, 0.155] | 0.715 | 0.758 | 1.000 | 0.185 | no concluyente |
| baja volatilidad 60 | 365 | confirmatory | 13 | 0.049 | [-0.155, 0.253] | 0.634 | 0.831 | 1.000 | 0.285 | no concluyente |
| reversión 1m | 30 | exploratory | 163 | -0.014 | [-0.053, 0.025] | 0.299 | 0.438 | 1.000 | 0.056 | no concluyente |
| reversión 1m | 90 | confirmatory | 62 | -0.026 | [-0.090, 0.038] | 0.398 | 0.414 | 1.000 | 0.092 | no concluyente |
| reversión 1m | 182 | exploratory | 30 | -0.035 | [-0.124, 0.054] | 0.501 | 0.373 | 1.000 | 0.127 | no concluyente |
| reversión 1m | 365 | confirmatory | 13 | -0.009 | [-0.177, 0.160] | 0.743 | 0.875 | 1.000 | 0.235 | no concluyente |
| momentum 12-1 | 30 | exploratory | 163 | 0.018 | [-0.030, 0.066] | 0.527 | 0.706 | 1.000 | 0.068 | no concluyente |
| momentum 12-1 | 90 | confirmatory | 62 | 0.013 | [-0.069, 0.094] | 0.797 | 0.955 | 1.000 | 0.116 | no concluyente |
| momentum 12-1 | 182 | exploratory | 30 | 0.014 | [-0.110, 0.139] | 0.742 | 0.988 | 1.000 | 0.176 | no concluyente |
| momentum 12-1 | 365 | confirmatory | 13 | -0.017 | [-0.200, 0.166] | 0.779 | 0.971 | 1.000 | 0.256 | no concluyente |

## Correlación entre horizontes del IC mensual y número efectivo de contrastes

| señal | h30 | h90 | h182 | h365 | contrastes efectivos (de 4) |
|---|---|---|---|---|---|
| ridge_price | `1.00; 0.60; 0.42; 0.31` | `0.60; 1.00; 0.72; 0.51` | `0.42; 0.72; 1.00; 0.72` | `0.31; 0.51; 0.72; 1.00` | 3.00 |
| baja volatilidad 60 | `1.00; 0.62; 0.50; 0.37` | `0.62; 1.00; 0.74; 0.54` | `0.50; 0.74; 1.00; 0.79` | `0.37; 0.54; 0.79; 1.00` | 3.00 |
| reversión 1m | `1.00; 0.54; 0.27; 0.18` | `0.54; 1.00; 0.55; 0.42` | `0.27; 0.55; 1.00; 0.69` | `0.18; 0.42; 0.69; 1.00` | 3.00 |
| momentum 12-1 | `1.00; 0.58; 0.40; 0.32` | `0.58; 1.00; 0.71; 0.46` | `0.40; 0.71; 1.00; 0.70` | `0.32; 0.46; 0.70; 1.00` | 3.00 |

Cada celda de correlación es la fila de ese horizonte (orden h30, h90, h182, h365).

## Cartera larga (tercil alto), tenencia = horizonte, neta de costes (supuesto)

Ventaja sobre la equiponderada del universo elegible con el mismo calendario (MH-3). `neta` = escenario `mid` (25 pb por lado); `epoch` y `today` = régimen de ITF.

| señal | h | n | ventaja bruta anual | t | neta epoch/mid | neta today/mid | rotación anual | break-even sin ITF (pb) |
|---|---|---|---|---|---|---|---|---|
| ridge_price | 30 | 163 | 2.4 % | 0.94 | 0.5 % | -0.0 % | 3.79 | 34 |
| ridge_price | 90 | 61 | 2.5 % | 0.87 | 1.7 % | 1.5 % | 1.58 | 93 |
| ridge_price | 182 | 29 | -0.3 % | -0.10 | -0.7 % | -0.8 % | 0.95 | 0 |
| ridge_price | 365 | 13 | -1.0 % | -0.29 | -1.2 % | -1.3 % | 0.50 | 0 |
| baja volatilidad 60 | 30 | 163 | 2.3 % | 0.91 | 1.4 % | 1.0 % | 2.20 | 63 |
| baja volatilidad 60 | 90 | 61 | 1.9 % | 0.71 | 1.3 % | 1.1 % | 1.47 | 79 |
| baja volatilidad 60 | 182 | 29 | 0.2 % | 0.07 | -0.0 % | -0.1 % | 0.76 | 22 |
| baja volatilidad 60 | 365 | 13 | -1.0 % | -0.30 | -1.2 % | -1.2 % | 0.44 | 0 |
| reversión 1m | 30 | 163 | 1.5 % | 0.63 | -2.3 % | -3.4 % | 7.41 | 11 |
| reversión 1m | 90 | 61 | 3.5 % | 1.53 | 2.1 % | 1.7 % | 2.87 | 67 |
| reversión 1m | 182 | 29 | 1.0 % | 0.35 | 0.3 % | 0.1 % | 1.48 | 40 |
| reversión 1m | 365 | 13 | -1.5 % | -0.80 | -1.7 % | -1.8 % | 0.68 | 0 |
| momentum 12-1 | 30 | 163 | 0.8 % | 0.31 | -0.2 % | -0.6 % | 2.32 | 21 |
| momentum 12-1 | 90 | 61 | 1.9 % | 0.63 | 1.3 % | 1.1 % | 1.44 | 81 |
| momentum 12-1 | 182 | 29 | -1.5 % | -0.39 | -1.9 % | -2.0 % | 0.99 | 0 |
| momentum 12-1 | 365 | 13 | 0.6 % | 0.17 | 0.4 % | 0.3 % | 0.66 | 65 |

## Qué no se puede concluir

- El MDE de cada celda supera el efecto de interés (0,05) salvo contrastes pareados; un `p` grande es ausencia de evidencia, no de señal.
- h30 y h182 son **exploratorios** (ADR 0050): se entrenaron porque MH-2 los declara viables (≥ 10 ventanas) y la baja volatilidad conserva colchón de coste en MH-3 (a h182 el colchón es estrecho: ver break-even de la tabla de cartera, ADR 0060); no pueden decir "supera a la referencia".
- El máx-t usa 4 horizontes por señal (familia pre-registrada); las 4 señales y los costes no se corrigen entre sí. Con meses como unidad y ~190 meses, a h365 solo hay ~13 ventanas independientes: el máx-t es aproximado.
- con sesgo de supervivencia: sin deslistadas sin precio; los cuatro horizontes comparten ciclo y datos, así que la curva no es evidencia independiente por horizonte.
- Costes y ITF son supuestos (ADR 0028, 0047).
