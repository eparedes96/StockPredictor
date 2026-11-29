# Backtest con costes y liquidez (CV-10): ibex35 h90

**Etiquetas obligatorias: con sesgo de supervivencia; costes y liquidez = supuesto; no concluyente por diseño (MDE de P1-0 > 0,05).** Investigación cuantitativa, no es una recomendación de inversión.

Run de origen (CV-8): `cv8_ibex35_h90_main_cbf2ad54e8e16242`; dataset `7b01f60ebc6048dd`; configuración `92192c0803e97721`; commit `eff2c044607a8ff6d7eaaa3f28cd148ba31c0b6c`. Test final: **no abierto**.

## Qué mide y qué no

- Rebalanceo **mensual** (primera fecha de decisión de cada mes; entrada al cierre de `t+1`), 184 rebalanceos entre 2008-04-11 y 2023-07-07 (solo bloques de test del walk-forward).
- Costes: bajo 10 pb, medio 25 pb, alto 50 pb por lado (supuesto, sin dato de bróker) más ITF 0,2 % en las compras de la pata larga: `epoch` lo aplica desde 2021-01-16, `today` en todo el histórico. Los pb son iguales en todas las épocas: la única diferencia entre regímenes es el ITF.
- **ITF**: tasa y fecha confirmadas solo en fuentes secundarias (ver ADR 0047); aplicado a todas las compras españolas porque no hay acciones en circulación para filtrar > 1.000 M€ (cota conservadora).
- Retorno **bruto de dividendos** (`adj_close`; los `close_only` sin dividendos). Sharpe con tasa libre cero. Sin coste de préstamo, financiación, retenciones ni impacto por tamaño. Las carteras largo-corto son un diagnóstico del contenido de la señal, no una estrategia ejecutable.
- La señal solo existe donde hay etiqueta madura: los nombres que desaparecen en menos de N días quedan fuera de la cartera, un sesgo adicional a favor del backtest.
- N de periodos: 184; con tan pocos periodos independientes los intervalos del Sharpe son anchos y ninguna diferencia entre carteras es concluyente.

## Liquidez

Umbral 1.000.000 EUR de valor negociado medio en 20 sesiones. Sobre 6003 filas (fecha de rebalanceo × empresa): 0 bajo el umbral (0.0 %), 571 sin volumen (9.5 %, `close_only`: no filtrables, marcadas). Mediana del valor negociado: 24.7 M EUR. El umbral no se ha tocado.

La equiponderada de referencia se calcula sobre el conjunto elegible de **cada señal** (filas con señal), por eso su Sharpe difiere un poco entre señales: el exceso sobre ella compara cada cartera con su propio universo.

Periodos-empresa sin valorar: 0; con salida de cotización dentro del periodo (último precio): 6 de 6003.

## Señal: Ridge (ridge_rank_8f)

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.60 | 0.56 / 0.50 / 0.41 | 0.53 / 0.47 / 0.38 | [0.03; 1.02] | 8.5 % | -39.5 % | 3.13 |
| tercil alto − bajo (diagnóstico) | 0.08 | 0.02 / -0.08 / -0.23 | -0.01 / -0.10 / -0.25 | [-0.51; 0.41] | -1.6 % | -60.6 % | 6.48 |
| ponderada por rango neutral (diagnóstico) | 0.02 | -0.05 / -0.14 / -0.29 | -0.07 / -0.16 / -0.31 | [-0.58; 0.35] | -2.9 % | -64.7 % | 6.42 |
| equiponderada (referencia) | 0.26 | 0.26 / 0.25 / 0.24 | 0.25 / 0.25 / 0.24 | [-0.24; 0.74] | 5.7 % | -49.3 % | 0.48 |
| quintil alto, solo largos (diagnóstico) | 0.67 | 0.61 / 0.53 / 0.40 | 0.56 / 0.48 / 0.35 | [0.06; 1.06] | 8.7 % | -34.2 % | 4.29 |
| quintil alto − bajo (diagnóstico) | 0.01 | -0.05 / -0.14 / -0.28 | -0.08 / -0.16 / -0.30 | [-0.58; 0.33] | -4.1 % | -81.9 % | 8.42 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: 2.8 %; quintil alto, solo largos (diagnóstico): 2.9 %.

## Señal: momentum 12-1

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.37 | 0.34 / 0.31 / 0.25 | 0.32 / 0.29 / 0.22 | [-0.13; 0.82] | 6.1 % | -43.4 % | 2.44 |
| tercil alto − bajo (diagnóstico) | -0.07 | -0.12 / -0.19 / -0.30 | -0.14 / -0.21 / -0.32 | [-0.62; 0.28] | -4.1 % | -70.1 % | 5.06 |
| ponderada por rango neutral (diagnóstico) | -0.07 | -0.11 / -0.18 / -0.29 | -0.13 / -0.20 / -0.31 | [-0.61; 0.29] | -4.0 % | -69.6 % | 4.89 |
| equiponderada (referencia) | 0.33 | 0.32 / 0.32 / 0.31 | 0.32 / 0.32 / 0.31 | [-0.17; 0.80] | 7.2 % | -48.1 % | 0.40 |
| quintil alto, solo largos (diagnóstico) | 0.39 | 0.36 / 0.31 / 0.23 | 0.33 / 0.29 / 0.21 | [-0.13; 0.83] | 6.5 % | -40.9 % | 3.21 |
| quintil alto − bajo (diagnóstico) | -0.09 | -0.14 / -0.20 / -0.31 | -0.16 / -0.22 / -0.33 | [-0.65; 0.25] | -6.1 % | -85.3 % | 6.38 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: -1.2 %; quintil alto, solo largos (diagnóstico): -0.7 %.

## Señal: reversión 1m

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.29 | 0.22 / 0.13 / -0.02 | 0.17 / 0.08 / -0.07 | [-0.34; 0.63] | 3.6 % | -62.7 % | 8.20 |
| tercil alto − bajo (diagnóstico) | 0.04 | -0.17 / -0.46 / -0.95 | -0.26 / -0.55 / -1.03 | [-1.01; 0.05] | -7.7 % | -83.9 % | 16.06 |
| ponderada por rango neutral (diagnóstico) | 0.10 | -0.10 / -0.39 / -0.86 | -0.18 / -0.47 / -0.94 | [-0.92; 0.12] | -6.4 % | -81.1 % | 15.64 |
| equiponderada (referencia) | 0.32 | 0.31 / 0.31 / 0.30 | 0.31 / 0.31 / 0.30 | [-0.18; 0.79] | 7.0 % | -48.4 % | 0.41 |
| quintil alto, solo largos (diagnóstico) | 0.32 | 0.25 / 0.15 / -0.00 | 0.19 / 0.10 / -0.05 | [-0.31; 0.64] | 4.7 % | -61.0 % | 9.56 |
| quintil alto − bajo (diagnóstico) | 0.16 | -0.02 / -0.28 / -0.69 | -0.09 / -0.35 / -0.76 | [-0.81; 0.24] | -6.3 % | -87.3 % | 19.15 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: -3.4 %; quintil alto, solo largos (diagnóstico): -2.3 %.

## Señal: baja volatilidad 60

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.53 | 0.50 / 0.46 / 0.39 | 0.48 / 0.44 / 0.37 | [0.00; 0.97] | 8.1 % | -42.0 % | 2.42 |
| tercil alto − bajo (diagnóstico) | -0.03 | -0.07 / -0.13 / -0.24 | -0.09 / -0.15 / -0.25 | [-0.59; 0.36] | -3.1 % | -65.5 % | 4.63 |
| ponderada por rango neutral (diagnóstico) | -0.01 | -0.06 / -0.12 / -0.22 | -0.07 / -0.13 / -0.23 | [-0.59; 0.38] | -2.6 % | -66.3 % | 4.49 |
| equiponderada (referencia) | 0.32 | 0.31 / 0.31 / 0.30 | 0.31 / 0.31 / 0.30 | [-0.18; 0.79] | 7.0 % | -48.4 % | 0.41 |
| quintil alto, solo largos (diagnóstico) | 0.47 | 0.43 / 0.37 / 0.27 | 0.39 / 0.33 / 0.23 | [-0.08; 0.89] | 6.3 % | -37.1 % | 3.42 |
| quintil alto − bajo (diagnóstico) | -0.06 | -0.10 / -0.17 / -0.27 | -0.12 / -0.19 / -0.29 | [-0.64; 0.33] | -4.9 % | -82.0 % | 6.26 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: 1.1 %; quintil alto, solo largos (diagnóstico): -0.7 %.

## Sensibilidad al filtro de liquidez (señal Ridge, sin intervalos)

### Variante `strict`

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.61 | 0.56 / 0.51 / 0.41 | 0.53 / 0.47 / 0.37 | n/d | 8.5 % | -36.7 % | 3.32 |
| tercil alto − bajo (diagnóstico) | 0.08 | 0.01 / -0.07 / -0.22 | -0.01 / -0.10 / -0.25 | n/d | -1.7 % | -64.0 % | 6.76 |
| ponderada por rango neutral (diagnóstico) | 0.02 | -0.04 / -0.13 / -0.27 | -0.06 / -0.15 / -0.29 | n/d | -2.9 % | -67.7 % | 6.61 |
| equiponderada (referencia) | 0.31 | 0.30 / 0.30 / 0.29 | 0.30 / 0.30 / 0.29 | n/d | 6.8 % | -48.4 % | 0.41 |
| quintil alto, solo largos (diagnóstico) | 0.62 | 0.55 / 0.47 / 0.34 | 0.51 / 0.43 / 0.29 | n/d | 7.7 % | -37.5 % | 4.39 |
| quintil alto − bajo (diagnóstico) | -0.06 | -0.12 / -0.21 / -0.35 | -0.14 / -0.23 / -0.37 | n/d | -6.3 % | -86.2 % | 8.71 |

### Variante `no_filter`

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.60 | 0.56 / 0.50 / 0.41 | 0.53 / 0.47 / 0.38 | n/d | 8.5 % | -39.5 % | 3.13 |
| tercil alto − bajo (diagnóstico) | 0.08 | 0.02 / -0.08 / -0.23 | -0.01 / -0.10 / -0.25 | n/d | -1.6 % | -60.6 % | 6.48 |
| ponderada por rango neutral (diagnóstico) | 0.02 | -0.05 / -0.14 / -0.29 | -0.07 / -0.16 / -0.31 | n/d | -2.9 % | -64.7 % | 6.42 |
| equiponderada (referencia) | 0.26 | 0.26 / 0.25 / 0.24 | 0.25 / 0.25 / 0.24 | n/d | 5.7 % | -49.3 % | 0.48 |
| quintil alto, solo largos (diagnóstico) | 0.67 | 0.61 / 0.53 / 0.40 | 0.56 / 0.48 / 0.35 | n/d | 8.7 % | -34.2 % | 4.29 |
| quintil alto − bajo (diagnóstico) | 0.01 | -0.05 / -0.14 / -0.28 | -0.08 / -0.16 / -0.30 | n/d | -4.1 % | -81.9 % | 8.42 |

## Lo que no se puede concluir

- El RankIC del Ridge es no concluyente por diseño; un Sharpe positivo de una cartera construida con esa señal tampoco es evidencia de señal. El filtro de lectura es el intervalo del Sharpe y la comparación con la equiponderada, no el valor puntual.
- El sesgo de supervivencia residual y la exclusión de nombres sin etiqueta inflan el resultado; ningún coste lo corrige.
- Se muestran 4 señales × 6 carteras × 6 escenarios de coste sin corrección por multiplicidad y con retornos mensuales autocorrelados por la señal; un intervalo del Sharpe que excluya el cero en una de estas celdas no es un contraste. Es descriptivo.
- Los costes son supuestos; el ITF real depende de la lista anual de la AEAT.

## Pregunta abierta para CV-11

El Sharpe del tercil alto largo del Ridge (0,60) frente al del largo-corto (0,08) indica que la ventaja del largo es casi toda exposición (beta o inclinación a baja volatilidad, que por sí sola da 0,53), no selección. CV-11 debería descomponerla frente a la equiponderada y a la baja volatilidad (regresión de los retornos de la cartera sobre ambas, con intervalo) antes de leer nada de estas cifras como contenido de la señal.
