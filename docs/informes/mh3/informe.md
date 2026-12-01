# MH-3: costes y rotación por horizonte (IBEX, solo precios)

**Etiquetas obligatorias: con sesgo de supervivencia; costes = supuesto; descriptivo, sin contraste ni selección.** Investigación cuantitativa, no es una recomendación de inversión.

Interim `143fa5ab0f3395d1`; configuración `0cc7706c6e203829`; commit `79df43226ca46e63a1ecf6f7309b93866ad3f482`. Test final: **no abierto** (reserva global de 3 años intacta, ADR 0021). Reglas sin entrenar: sin hashes de modelo ni presupuesto de trials.

## Qué mide

- Cartera: **tercil alto, solo largos, equiponderada**; tenencia = el horizonte (rebalanceo cada `N` días naturales entre entradas, sin solape; la tenencia real media figura en la tabla). Referencia: equiponderada del universo elegible con el mismo calendario.
- Ventana: fuera de muestra del walk-forward (train 8 años, embargo 5 sesiones, reserva final apartada), la de P1-0 y MH-2. Liquidez pre-registrada (1 M EUR, filas sin volumen pasan marcadas).
- Costes: low 10 pb, mid 25 pb, high 50 pb por lado sobre el nominal negociado más ITF 0,2 % en compras (`epoch` desde 2021-01-16, `today` en todo el histórico). ITF verificado solo en fuentes secundarias (ADR 0047, `docs/limitaciones.md`); no se han verificado los pb.
- **Break-even** = pb por lado a los que la media por periodo de (cartera − equiponderada) se anula (o la de la cartera frente a efectivo). Es lineal en el coste; la rotación de la referencia se descuenta. Retorno bruto de dividendos, sin préstamo ni impacto.
- **Lectura.** Con `n` periodos pequeños (h365 ≈ 1 por año) la ventaja bruta rara vez se distingue de cero (`t` en la tabla); un break-even solo informa del colchón si `|t| ≥ 2`. Ninguna celda es evidencia de señal; el RankIC sigue no concluyente (MDE ≥ 0,068).

**Resumen.** Ventaja bruta con |t| ≥ 2 en 0 de 12 celdas; el break-even de la columna `sin ITF` es el cuadro de salida (pb por lado a los que cada horizonte pierde la ventaja bruta; los escenarios pre-registrados son 10, 25 y 50).

## Rotación y ventaja bruta

| h | señal | n | tenencia media (d) | rotación anual (cartera / ref.) | ventaja bruta anual | t | break-even sin ITF (pb) | epoch | today |
|---|---|---|---|---|---|---|---|---|---|
| 30 | baja volatilidad 60 | 163 | 35 | 2.20 / 0.35 | 2.5 % | 0.96 | 67 | 66 | 57 |
| 30 | momentum 12-1 | 163 | 35 | 2.33 / 0.35 | 0.8 % | 0.31 | 20 | 19 | 10 |
| 30 | reversión 1m | 163 | 35 | 7.41 / 0.35 | 0.7 % | 0.30 | 5 | 3 | 0 (sin ventaja) |
| 90 | baja volatilidad 60 | 61 | 91 | 1.47 / 0.24 | 1.9 % | 0.70 | 79 | 77 | 69 |
| 90 | momentum 12-1 | 61 | 91 | 1.46 / 0.24 | 2.0 % | 0.65 | 83 | 81 | 73 |
| 90 | reversión 1m | 61 | 91 | 2.85 / 0.24 | 2.5 % | 1.08 | 48 | 46 | 38 |
| 182 | baja volatilidad 60 | 29 | 186 | 0.75 / 0.18 | 0.6 % | 0.17 | 55 | 54 | 45 |
| 182 | momentum 12-1 | 29 | 186 | 0.99 / 0.18 | -1.3 % | -0.35 | 0 (sin ventaja) | 0 (sin ventaja) | 0 (sin ventaja) |
| 182 | reversión 1m | 29 | 186 | 1.48 / 0.18 | 0.9 % | 0.31 | 36 | 34 | 26 |
| 365 | baja volatilidad 60 | 13 | 374 | 0.44 / 0.13 | -1.3 % | -0.38 | 0 (sin ventaja) | 0 (sin ventaja) | 0 (sin ventaja) |
| 365 | momentum 12-1 | 13 | 374 | 0.66 / 0.13 | 0.6 % | 0.17 | 65 | 64 | 55 |
| 365 | reversión 1m | 13 | 374 | 0.68 / 0.13 | -1.3 % | -0.74 | 0 (sin ventaja) | 0 (sin ventaja) | 0 (sin ventaja) |

## Ventaja neta anual sobre la equiponderada (supuesto)

| h | señal | bruta | epoch low / mid / high | today low / mid / high |
|---|---|---|---|---|
| 30 | baja volatilidad 60 | 2.5 % | 2.0 % / 1.5 % / 0.6 % | 1.7 % / 1.2 % / 0.3 % |
| 30 | momentum 12-1 | 0.8 % | 0.3 % / -0.3 % / -1.2 % | 0.0 % / -0.6 % / -1.6 % |
| 30 | reversión 1m | 0.7 % | -0.9 % / -3.0 % / -6.6 % | -2.1 % / -4.2 % / -7.7 % |
| 90 | baja volatilidad 60 | 1.9 % | 1.6 % / 1.3 % / 0.7 % | 1.4 % / 1.1 % / 0.5 % |
| 90 | momentum 12-1 | 2.0 % | 1.7 % / 1.3 % / 0.7 % | 1.5 % / 1.1 % / 0.5 % |
| 90 | reversión 1m | 2.5 % | 1.9 % / 1.1 % / -0.2 % | 1.4 % / 0.7 % / -0.6 % |
| 182 | baja volatilidad 60 | 0.6 % | 0.5 % / 0.3 % / 0.0 % | 0.4 % / 0.2 % / -0.1 % |
| 182 | momentum 12-1 | -1.3 % | -1.5 % / -1.7 % / -2.1 % | -1.6 % / -1.9 % / -2.3 % |
| 182 | reversión 1m | 0.9 % | 0.6 % / 0.2 % / -0.4 % | 0.4 % / 0.0 % / -0.6 % |
| 365 | baja volatilidad 60 | -1.3 % | -1.4 % / -1.4 % / -1.6 % | -1.4 % / -1.5 % / -1.6 % |
| 365 | momentum 12-1 | 0.6 % | 0.5 % / 0.4 % / 0.1 % | 0.4 % / 0.3 % / 0.0 % |
| 365 | reversión 1m | -1.3 % | -1.4 % / -1.6 % / -1.9 % | -1.5 % / -1.7 % / -1.9 % |

## Break-even de la cartera frente a efectivo (pb por lado)

| h | señal | retorno bruto anual cartera | sin ITF | epoch | today |
|---|---|---|---|---|---|
| 30 | baja volatilidad 60 | 8.8 % | 198 | 196 | 187 |
| 30 | momentum 12-1 | 7.3 % | 155 | 153 | 145 |
| 30 | reversión 1m | 7.0 % | 47 | 45 | 37 |
| 90 | baja volatilidad 60 | 8.4 % | 285 | 283 | 275 |
| 90 | momentum 12-1 | 8.5 % | 291 | 290 | 281 |
| 90 | reversión 1m | 9.0 % | 158 | 157 | 148 |
| 182 | baja volatilidad 60 | 8.5 % | 566 | 564 | 555 |
| 182 | momentum 12-1 | 6.6 % | 335 | 333 | 324 |
| 182 | reversión 1m | 8.8 % | 302 | 301 | 292 |
| 365 | baja volatilidad 60 | 9.6 % | 1076 | 1075 | 1065 |
| 365 | momentum 12-1 | 11.5 % | 890 | 889 | 879 |
| 365 | reversión 1m | 9.5 % | 718 | 717 | 708 |

## Lo que no se puede concluir

- Los costes son supuestos (pb sin dato de bróker; ITF por fuentes secundarias y aplicado a todas las compras, cota conservadora). No hay impacto por tamaño, préstamo, financiación ni retenciones.
- Pocos periodos y retornos de periodos adyacentes dependientes del régimen de mercado: el error típico de la ventaja es grande, sobre todo a h182 y h365.
- Sesgo de supervivencia del universo y exclusión de nombres sin precio: favorecen a la cartera. Ningún coste lo corrige.
- 4 horizontes × 3 señales × escenarios sin corrección por familia; es descriptivo. La condición de ADR 0050 para entrenar h30 y h182 ("MH-3 no anula la ventaja") se lee en la tabla, no la decide este informe.
