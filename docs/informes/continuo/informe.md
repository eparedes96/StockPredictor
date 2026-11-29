# Ganancia de potencia con el Mercado Continuo (solo precios)
**Resultados con sesgo de supervivencia, mayor en el Continuo que en el IBEX** (ver sección 4). Mismos precios de Yahoo, señales, horizontes, train mínimo (8 años), bloque reservado y reglas que P1-0 (`informe.md`). Datos: 2000-01-03 a 2026-11-27; commit `99f6252c57c4eebcdd858d30fb0b2eb96753f5f4`.

## 1. Antes y después
`σ` = desviación típica del RankIC entre fechas (mediana de los tres baselines); `σ azar` = la que daría solo el ruido de muestreo del corte transversal (permutación); `σ régimen` = √(σ² − σ azar²): variación del RankIC entre fechas que no depende de cuántos nombres haya. Ampliar nombres solo reduce `σ azar`.

| Universo | H | Miembros/fecha | Con target | N_eff | σ | σ azar | σ régimen | MDE titular | MDE con infinitos nombres | MDE por baseline | N necesarias | Etiqueta |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ibex | h90 | 34,9 | 26,6 | 62 | 0,320 | 0,190 | 0,257 | 0,116 | 0,093 | 0,091 a 0,128 | 322 | no concluyente por diseño |
| ibex | h365 | 34,9 | 26,2 | 13 | 0,309 | 0,188 | 0,245 | 0,256 | 0,208 | 0,234 a 0,282 | 300 | no concluyente por diseño |
| continuo | h90 | 83,0 | 82,5 | 62 | 0,224 | 0,107 | 0,197 | 0,081 | 0,071 | 0,060 a 0,097 | 157 | no concluyente por diseño |
| continuo | h365 | 81,8 | 81,2 | 13 | 0,227 | 0,103 | 0,202 | 0,188 | 0,171 | 0,143 a 0,231 | 162 | no concluyente por diseño |
| continuo_liquido | h90 | 39,7 | 39,5 | 62 | 0,295 | 0,157 | 0,250 | 0,107 | 0,090 | 0,078 a 0,111 | 274 | no concluyente por diseño |
| continuo_liquido | h365 | 39,1 | 38,8 | 13 | 0,274 | 0,154 | 0,227 | 0,227 | 0,192 | 0,192 a 0,239 | 236 | no concluyente por diseño |

## 2. RankIC y MDE por señal (train 8 años)
| Universo | H | Señal | RankIC (sub.) | σ | Error típico | MDE (t) |
|---|---|---|---|---|---|---|
| ibex | h90 | momentum_12_1 | 0,0127 | 0,320 | 0,0407 | 0,116 |
| ibex | h90 | low_vol_60 | 0,0303 | 0,352 | 0,0449 | 0,128 |
| ibex | h90 | reversal_1m | -0,0261 | 0,251 | 0,0319 | 0,091 |
| ibex | h365 | momentum_12_1 | -0,0168 | 0,309 | 0,0841 | 0,256 |
| ibex | h365 | low_vol_60 | 0,0483 | 0,341 | 0,0928 | 0,282 |
| ibex | h365 | reversal_1m | -0,0091 | 0,283 | 0,0770 | 0,234 |
| continuo | h90 | momentum_12_1 | 0,0641 | 0,224 | 0,0285 | 0,081 |
| continuo | h90 | low_vol_60 | 0,0769 | 0,267 | 0,0340 | 0,097 |
| continuo | h90 | reversal_1m | -0,0172 | 0,166 | 0,0212 | 0,060 |
| continuo | h365 | momentum_12_1 | 0,0978 | 0,227 | 0,0618 | 0,188 |
| continuo | h365 | low_vol_60 | 0,1055 | 0,279 | 0,0758 | 0,231 |
| continuo | h365 | reversal_1m | -0,0241 | 0,173 | 0,0471 | 0,143 |
| continuo_liquido | h90 | momentum_12_1 | 0,0067 | 0,295 | 0,0376 | 0,107 |
| continuo_liquido | h90 | low_vol_60 | 0,0439 | 0,306 | 0,0390 | 0,111 |
| continuo_liquido | h90 | reversal_1m | -0,0179 | 0,216 | 0,0275 | 0,078 |
| continuo_liquido | h365 | momentum_12_1 | -0,0007 | 0,274 | 0,0746 | 0,227 |
| continuo_liquido | h365 | low_vol_60 | 0,0920 | 0,289 | 0,0785 | 0,239 |
| continuo_liquido | h365 | reversal_1m | -0,0050 | 0,231 | 0,0630 | 0,192 |

`MDE con infinitos nombres` = MDE con `σ azar = 0`, es decir, solo con `σ régimen` y el mismo N_eff: la mejor cota que puede dar añadir nombres del mismo mercado. Es una extrapolación sobre la descomposición de arriba (supone que el ruido de muestreo y el régimen son independientes), no una medida.

## 3. Nombres con target por año (h90)
| Año | ibex | continuo | continuo_liquido |
|---|---|---|---|
| 2000 | 11,0 | 29,2 | 15,0 |
| 2001 | 14,9 | 37,3 | 18,2 |
| 2002 | 17,3 | 49,6 | 21,4 |
| 2003 | 18,6 | 54,2 | 22,8 |
| 2004 | 20,0 | 55,0 | 25,4 |
| 2005 | 20,5 | 56,2 | 31,0 |
| 2006 | 20,4 | 60,2 | 37,5 |
| 2007 | 20,8 | 68,2 | 47,2 |
| 2008 | 23,4 | 77,0 | 42,8 |
| 2009 | 24,7 | 77,5 | 35,7 |
| 2010 | 26,0 | 78,7 | 36,0 |
| 2011 | 27,8 | 81,5 | 36,2 |
| 2012 | 27,8 | 82,5 | 32,9 |
| 2013 | 28,8 | 82,3 | 36,2 |
| 2014 | 26,9 | 84,2 | 44,1 |
| 2015 | 27,3 | 88,7 | 46,2 |
| 2016 | 29,4 | 93,2 | 43,6 |
| 2017 | 29,8 | 97,3 | 46,8 |
| 2018 | 31,0 | 101,0 | 51,4 |
| 2019 | 31,5 | 103,0 | 48,2 |
| 2020 | 31,7 | 103,6 | 49,2 |
| 2021 | 33,8 | 107,4 | 49,8 |
| 2022 | 34,0 | 109,0 | 49,2 |
| 2023 | 35,0 | 109,5 | 45,1 |
| 2024 | 35,0 | 110,9 | 45,3 |
| 2025 | 35,0 | 114,4 | 52,9 |
| 2026 | 35,0 | 115,6 | 56,1 |

## 4. Limitaciones (leer antes de usar las cifras)
- **Sesgo de supervivencia mayor que en P1-0.** El Continuo es la lista de hoy (122 nombres en la página de Bolsamanía el 2026-11-29, 117 con precio en Yahoo tras la descarga) más las salidas del IBEX con precio. Faltan las empresas del Continuo que se deslistaron sin haber estado en el IBEX: no hay fuente gratuita de composición histórica del Continuo (BME no publica la serie; no verificado que otra lo haga). Por eso los RankIC medios del universo `continuo` (p. ej. momentum +0,06 a +0,10, baja volatilidad +0,08 a +0,11) **no son evidencia de señal**: tienen la firma del sesgo (solo entran las que sobrevivieron) y no se interpretan. Este informe mide dispersión (σ, MDE), no nivel.
- **Pertenencia al Continuo = vida con precio en Yahoo** (primera a última sesión). No es una composición oficial; empresas que pasaron a otro segmento o cotizan en varios no se distinguen.
- **Liquidez** (`continuo_liquido`): mediana de 60 sesiones de `close_split_adjusted` × `volume` ≥ 1 M€, umbral fijado antes de ver métricas. El volumen de Yahoo puede no estar ajustado por splits (no verificado).
- **Precios.** Un solo proveedor (Yahoo, `adj_close`), con los problemas ya conocidos (ADR 0033). Sin Bolsamanía en ningún universo, para que el antes y el después usen exactamente la misma fuente. El `ibex` de aquí difiere en milésimas de P1-0 (0,256 frente a 0,258 en h365) porque el calendario de sesiones es ahora la unión de más empresas.
- **Tickers.** 80 de 122 se resolvieron por la búsqueda de Yahoo y 42 por código candidato probado a mano; cinco candidatos dieron 404 en Yahoo y quedan fuera (CAM, CVA, ECR, ISE, URB; Ercros es una empresa activa, el código candidato será erróneo). La identidad (nombre largo de Yahoo) no se ha revisado empresa a empresa (`reviewed = false`; riesgo de ticker reutilizado, como GAM).
- **N_eff es el mismo** que en P1-0: depende de las fechas, no de los nombres.

## 5. Lectura
- Ampliar al Continuo baja el MDE, pero no lo lleva a 0,05 en ninguna variante: a h90 de 0,116 a 0,081 (todo el Continuo) o 0,107 (solo líquidas); a h365 de 0,256 a 0,188 o 0,227.
- La mejora viene de más nombres con poca liquidez: filtrando por liquidez, casi desaparece. Es la parte menos operable y la más sesgada por supervivencia.
- Aun con infinitos nombres, el MDE no baja de ~0,07 (h90) ni de ~0,17 (h365): lo limita `σ régimen` con N_eff fijo. Para 0,05 hace falta más historia o más mercados con ciclo distinto, no más nombres españoles.
- Regla del go/no-go 1 (ADR 0027): el MDE a h90 con el Continuo sigue > 0,05, así que la regla llevaría al IBEX a universo de validación técnica. **No se aplica todavía**: Enrique decide junto con el resultado de la historia anterior a 2006; este informe solo aporta el número.

