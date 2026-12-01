# CO-1: universo elegible del Mercado Continuo por liquidez

**Etiqueta obligatoria de todo resultado en este universo: sesgo de supervivencia reforzado.**

- Regla (ADR 0053, cantidades del ADR 0036 fijadas antes de ver métricas): fila de precio ese día y mediana de 60 sesiones (mínimo 48) de `close_split_adjusted` × `volume` ≥ 1,000,000 EUR nominales, solo con datos hasta la fecha.
- Datos: interim `2a98502b6371a618`, 2000-01-03 a 2026-11-27. Empresas con precio: 131 (bolsamania: 11, yahoo: 120). Sin volumen (nunca elegibles): 11. Alguna vez elegibles: 94. Filas elegibles: 273357.
- Reproducibilidad: `eligible.parquet` sha256 `2385a728c5556e53…`, commit `dce3ed4fda`.

## 1. Cuántos valores entran por año
| Año (30 jun) | Con precio | Con volumen | Elegibles |
|---|---|---|---|
| 2000 | 39 | 39 | 16 |
| 2001 | 43 | 43 | 20 |
| 2002 | 51 | 51 | 22 |
| 2003 | 54 | 54 | 23 |
| 2004 | 55 | 55 | 26 |
| 2005 | 56 | 56 | 31 |
| 2006 | 61 | 61 | 35 |
| 2007 | 76 | 69 | 49 |
| 2008 | 84 | 78 | 41 |
| 2009 | 84 | 78 | 38 |
| 2010 | 86 | 80 | 35 |
| 2011 | 87 | 83 | 37 |
| 2012 | 89 | 84 | 34 |
| 2013 | 89 | 84 | 36 |
| 2014 | 91 | 86 | 47 |
| 2015 | 96 | 91 | 47 |
| 2016 | 99 | 95 | 43 |
| 2017 | 103 | 100 | 50 |
| 2018 | 105 | 102 | 57 |
| 2019 | 108 | 105 | 49 |
| 2020 | 107 | 105 | 51 |
| 2021 | 111 | 111 | 49 |
| 2022 | 112 | 112 | 52 |
| 2023 | 113 | 113 | 45 |
| 2024 | 114 | 114 | 47 |
| 2025 | 117 | 117 | 56 |
| 2026 | 119 | 119 | 56 |

## 2. Contraste con la única composición conocida (IBEX 35)
La regla no sustituye a una composición, pero se puede medir cuántos miembros reales del IBEX captura (columna "Elegibles" frente a "Con precio"). Los elegibles que no son IBEX son el resto del Continuo líquido.

| Año (30 jun) | Miembros IBEX (BME) | Con precio | Elegibles | Elegibles total | Elegibles no IBEX |
|---|---|---|---|---|---|
| 2000 | 35 | 13 | 13 | 16 | 3 |
| 2001 | 35 | 16 | 16 | 20 | 4 |
| 2002 | 35 | 18 | 18 | 22 | 4 |
| 2003 | 35 | 19 | 19 | 23 | 4 |
| 2004 | 35 | 20 | 20 | 26 | 6 |
| 2005 | 34 | 20 | 20 | 31 | 11 |
| 2006 | 35 | 20 | 20 | 35 | 15 |
| 2007 | 35 | 28 | 21 | 49 | 28 |
| 2008 | 34 | 29 | 23 | 41 | 18 |
| 2009 | 35 | 31 | 25 | 38 | 13 |
| 2010 | 35 | 32 | 26 | 35 | 9 |
| 2011 | 35 | 32 | 28 | 37 | 9 |
| 2012 | 35 | 32 | 28 | 34 | 6 |
| 2013 | 35 | 33 | 29 | 36 | 7 |
| 2014 | 35 | 32 | 27 | 47 | 20 |
| 2015 | 34 | 32 | 28 | 47 | 19 |
| 2016 | 35 | 34 | 30 | 43 | 13 |
| 2017 | 35 | 34 | 31 | 50 | 19 |
| 2018 | 35 | 34 | 32 | 57 | 25 |
| 2019 | 35 | 34 | 31 | 49 | 18 |
| 2020 | 35 | 34 | 32 | 51 | 19 |
| 2021 | 35 | 34 | 34 | 49 | 15 |
| 2022 | 35 | 34 | 34 | 52 | 18 |
| 2023 | 35 | 35 | 35 | 45 | 10 |
| 2024 | 35 | 35 | 35 | 47 | 12 |
| 2025 | 35 | 35 | 35 | 56 | 21 |
| 2026 | 35 | 35 | 35 | 56 | 21 |

## 3. Sesgo de supervivencia reforzado
Salidas visibles en las series de precio (empresas cuya serie termina antes del final de los datos), por año:

| Año de la última sesión | Salidas con serie de precio |
|---|---|
| 2007 | 1 |
| 2008 | 1 |
| 2011 | 3 |
| 2015 | 1 |
| 2017 | 1 |
| 2018 | 1 |
| 2020 | 2 |
| 2021 | 1 |
| 2026 | 1 |

Emisores del IPP de la CNMV (`data/reference/ipp_issuers.csv`, CO-0): 316 candidatos a acción; 102 con serie de Yahoo, 56 solo con Bolsamanía (sin volumen: no pueden pasar la regla) y 158 sin precio localizado. De los 39 marcados como salida (absorbidos, en liquidación, extinguidos o dados de baja), **22 (56,4 %) no tienen precio gratuito localizado** (cota superior: CO-0 da 19 a 22 según cómo se cuenten los ambiguos y las sucesoras), 17 solo Bolsamanía y 0 Yahoo. El IPP no fecha la salida, así que ese porcentaje no se puede repartir por año.

**Lectura.** El universo contiene la mejor aproximación gratuita a "valores negociables con volumen" en cada fecha, pero faltan las deslistadas sin precio (de las salidas visibles en el IPP, el porcentaje de arriba no tiene precio; es una cota, no una medida del total). Eso favorece a los supervivientes: los RankIC medios del universo no se interpretan como señal y todo resultado lleva la etiqueta de arriba.

## 4. Límites sin verificar
- Que el volumen de Yahoo esté ajustado por splits (el valor negociado puede quedar distorsionado en torno a cada split).
- Que cada serie de Yahoo sea la misma empresa durante todo el historial (reutilización de tickers).
- Umbral nominal en EUR sin ajustar por inflación; el universo líquido de 2000 es mucho menor que el de 2018.
- Los 347 saltos de cierre sin clasificar del interim no afectan a la elegibilidad, pero sí al target de esas empresas.
