# Backtest con costes y liquidez (CV-10): ibex35 h365

**Etiquetas obligatorias: con sesgo de supervivencia; costes y liquidez = supuesto; no concluyente por diseño (MDE de P1-0 > 0,05).** Investigación cuantitativa, no es una recomendación de inversión.

Run de origen (CV-8): `cv8_ibex35_h365_main_d9d83615659b1325`; dataset `3430092250d7d812`; configuración `30de35b016ea561f`; commit `e2ab289f31645ddb17e26a3c16293e9494f6505d`. Test final: **no abierto**.

## Qué mide y qué no

- Rebalanceo **mensual** (primera fecha de decisión de cada mes; entrada al cierre de `t+1`), 165 rebalanceos entre 2009-01-30 y 2022-09-30 (solo bloques de test del walk-forward).
- Costes: bajo 10 pb, medio 25 pb, alto 50 pb por lado (supuesto, sin dato de bróker) más ITF 0,2 % en las compras de la pata larga: `epoch` lo aplica desde 2021-01-16, `today` en todo el histórico. Los pb son iguales en todas las épocas: la única diferencia entre regímenes es el ITF.
- **ITF**: tasa y fecha confirmadas solo en fuentes secundarias (ver ADR 0047); aplicado a todas las compras españolas porque no hay acciones en circulación para filtrar > 1.000 M€ (cota conservadora).
- Retorno **bruto de dividendos** (`adj_close`; los `close_only` sin dividendos). Sharpe con tasa libre cero. Sin coste de préstamo, financiación, retenciones ni impacto por tamaño. Las carteras largo-corto son un diagnóstico del contenido de la señal, no una estrategia ejecutable.
- La señal solo existe donde hay etiqueta madura: los nombres que desaparecen en menos de N días quedan fuera de la cartera, un sesgo adicional a favor del backtest.
- N de periodos: 165; con tan pocos periodos independientes los intervalos del Sharpe son anchos y ninguna diferencia entre carteras es concluyente.

## Liquidez

Umbral 1.000.000 EUR de valor negociado medio en 20 sesiones. Sobre 5263 filas (fecha de rebalanceo × empresa): 0 bajo el umbral (0.0 %), 396 sin volumen (7.5 %, `close_only`: no filtrables, marcadas). Mediana del valor negociado: 25.4 M EUR. El umbral no se ha tocado.

La equiponderada de referencia se calcula sobre el conjunto elegible de **cada señal** (filas con señal), por eso su Sharpe difiere un poco entre señales: el exceso sobre ella compara cada cartera con su propio universo.

Periodos-empresa sin valorar: 0; con salida de cotización dentro del periodo (último precio): 3 de 5263.

## Señal: Ridge (ridge_rank_8f)

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.63 | 0.59 / 0.53 / 0.43 | 0.55 / 0.49 / 0.39 | [0.04; 1.05] | 8.2 % | -23.4 % | 3.09 |
| tercil alto − bajo (diagnóstico) | 0.00 | -0.06 / -0.15 / -0.31 | -0.09 / -0.18 / -0.33 | [-0.72; 0.42] | -3.2 % | -59.9 % | 6.34 |
| ponderada por rango neutral (diagnóstico) | 0.04 | -0.03 / -0.12 / -0.27 | -0.05 / -0.14 / -0.29 | [-0.67; 0.45] | -2.5 % | -58.7 % | 6.33 |
| equiponderada (referencia) | 0.39 | 0.39 / 0.38 / 0.37 | 0.38 / 0.38 / 0.37 | [-0.14; 0.93] | 8.0 % | -38.9 % | 0.43 |
| quintil alto, solo largos (diagnóstico) | 0.78 | 0.72 / 0.64 / 0.50 | 0.67 / 0.59 / 0.45 | [0.12; 1.17] | 9.3 % | -22.9 % | 4.03 |
| quintil alto − bajo (diagnóstico) | 0.02 | -0.04 / -0.12 / -0.27 | -0.06 / -0.15 / -0.29 | [-0.66; 0.44] | -3.5 % | -75.5 % | 8.18 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: 0.2 %; quintil alto, solo largos (diagnóstico): 1.3 %.

## Señal: momentum 12-1

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.52 | 0.49 / 0.45 / 0.38 | 0.47 / 0.43 / 0.36 | [-0.02; 0.99] | 7.9 % | -29.7 % | 2.39 |
| tercil alto − bajo (diagnóstico) | 0.02 | -0.03 / -0.10 / -0.22 | -0.05 / -0.12 / -0.24 | [-0.64; 0.48] | -2.2 % | -60.3 % | 4.88 |
| ponderada por rango neutral (diagnóstico) | -0.02 | -0.07 / -0.14 / -0.26 | -0.09 / -0.16 / -0.27 | [-0.65; 0.43] | -3.0 % | -60.7 % | 4.78 |
| equiponderada (referencia) | 0.44 | 0.43 / 0.43 / 0.42 | 0.43 / 0.42 / 0.41 | [-0.10; 0.97] | 9.0 % | -38.9 % | 0.39 |
| quintil alto, solo largos (diagnóstico) | 0.59 | 0.55 / 0.49 / 0.41 | 0.52 / 0.46 / 0.38 | [0.01; 1.01] | 8.9 % | -25.0 % | 3.14 |
| quintil alto − bajo (diagnóstico) | -0.10 | -0.15 / -0.22 / -0.33 | -0.17 / -0.24 / -0.35 | [-0.72; 0.34] | -6.0 % | -78.3 % | 6.42 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: -1.0 %; quintil alto, solo largos (diagnóstico): -0.1 %.

## Señal: reversión 1m

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.35 | 0.28 / 0.18 / 0.01 | 0.22 / 0.12 / -0.05 | [-0.39; 0.76] | 4.4 % | -57.9 % | 8.34 |
| tercil alto − bajo (diagnóstico) | -0.14 | -0.36 / -0.66 / -1.18 | -0.45 / -0.75 / -1.26 | [-1.20; -0.17] | -10.6 % | -84.6 % | 16.44 |
| ponderada por rango neutral (diagnóstico) | -0.17 | -0.39 / -0.71 / -1.23 | -0.48 / -0.80 / -1.32 | [-1.24; -0.19] | -10.7 % | -85.0 % | 15.76 |
| equiponderada (referencia) | 0.43 | 0.43 / 0.42 / 0.41 | 0.42 / 0.42 / 0.41 | [-0.12; 0.96] | 8.8 % | -39.0 % | 0.40 |
| quintil alto, solo largos (diagnóstico) | 0.24 | 0.16 / 0.06 / -0.11 | 0.10 / 0.00 / -0.16 | [-0.48; 0.61] | 1.8 % | -67.4 % | 9.45 |
| quintil alto − bajo (diagnóstico) | -0.23 | -0.42 / -0.69 / -1.14 | -0.50 / -0.77 / -1.22 | [-1.21; -0.20] | -14.7 % | -92.4 % | 18.92 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: -4.4 %; quintil alto, solo largos (diagnóstico): -7.1 %.

## Señal: baja volatilidad 60

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.62 | 0.59 / 0.55 / 0.48 | 0.57 / 0.52 / 0.45 | [0.03; 1.11] | 9.2 % | -30.8 % | 2.36 |
| tercil alto − bajo (diagnóstico) | 0.01 | -0.04 / -0.10 / -0.20 | -0.06 / -0.12 / -0.22 | [-0.64; 0.46] | -2.1 % | -57.3 % | 4.47 |
| ponderada por rango neutral (diagnóstico) | -0.04 | -0.09 / -0.15 / -0.25 | -0.11 / -0.17 / -0.27 | [-0.70; 0.42] | -3.2 % | -61.3 % | 4.44 |
| equiponderada (referencia) | 0.43 | 0.43 / 0.42 / 0.41 | 0.42 / 0.42 / 0.41 | [-0.11; 0.96] | 8.8 % | -39.0 % | 0.40 |
| quintil alto, solo largos (diagnóstico) | 0.53 | 0.48 / 0.42 / 0.32 | 0.44 / 0.38 / 0.28 | [-0.06; 0.96] | 6.9 % | -29.1 % | 3.38 |
| quintil alto − bajo (diagnóstico) | -0.11 | -0.15 / -0.22 / -0.33 | -0.18 / -0.24 / -0.35 | [-0.78; 0.33] | -6.3 % | -79.5 % | 6.19 |

Exceso anual neto sobre la equiponderada (epoch, coste medio): tercil alto, solo largos: 0.4 %; quintil alto, solo largos (diagnóstico): -1.9 %.

## Sensibilidad al filtro de liquidez (señal Ridge, sin intervalos)

### Variante `strict`

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.72 | 0.67 / 0.60 / 0.50 | 0.63 / 0.57 / 0.46 | n/d | 9.2 % | -21.9 % | 3.25 |
| tercil alto − bajo (diagnóstico) | 0.04 | -0.03 / -0.12 / -0.26 | -0.05 / -0.14 / -0.29 | n/d | -2.6 % | -56.7 % | 6.62 |
| ponderada por rango neutral (diagnóstico) | 0.02 | -0.04 / -0.13 / -0.28 | -0.07 / -0.15 / -0.30 | n/d | -2.9 % | -59.8 % | 6.50 |
| equiponderada (referencia) | 0.43 | 0.42 / 0.42 / 0.41 | 0.42 / 0.41 / 0.40 | n/d | 8.7 % | -38.4 % | 0.40 |
| quintil alto, solo largos (diagnóstico) | 0.83 | 0.76 / 0.67 / 0.53 | 0.71 / 0.62 / 0.48 | n/d | 9.7 % | -22.2 % | 4.18 |
| quintil alto − bajo (diagnóstico) | 0.04 | -0.02 / -0.11 / -0.25 | -0.05 / -0.13 / -0.28 | n/d | -3.2 % | -72.9 % | 8.41 |

### Variante `no_filter`

| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto | IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |
|---|---|---|---|---|---|---|---|
| tercil alto, solo largos | 0.63 | 0.59 / 0.53 / 0.43 | 0.55 / 0.49 / 0.39 | n/d | 8.2 % | -23.4 % | 3.09 |
| tercil alto − bajo (diagnóstico) | 0.00 | -0.06 / -0.15 / -0.31 | -0.09 / -0.18 / -0.33 | n/d | -3.2 % | -59.9 % | 6.34 |
| ponderada por rango neutral (diagnóstico) | 0.04 | -0.03 / -0.12 / -0.27 | -0.05 / -0.14 / -0.29 | n/d | -2.5 % | -58.7 % | 6.33 |
| equiponderada (referencia) | 0.39 | 0.39 / 0.38 / 0.37 | 0.38 / 0.38 / 0.37 | n/d | 8.0 % | -38.9 % | 0.43 |
| quintil alto, solo largos (diagnóstico) | 0.78 | 0.72 / 0.64 / 0.50 | 0.67 / 0.59 / 0.45 | n/d | 9.3 % | -22.9 % | 4.03 |
| quintil alto − bajo (diagnóstico) | 0.02 | -0.04 / -0.12 / -0.27 | -0.06 / -0.15 / -0.29 | n/d | -3.5 % | -75.5 % | 8.18 |

## Lo que no se puede concluir

- El RankIC del Ridge es no concluyente por diseño; un Sharpe positivo de una cartera construida con esa señal tampoco es evidencia de señal. El filtro de lectura es el intervalo del Sharpe y la comparación con la equiponderada, no el valor puntual.
- El sesgo de supervivencia residual y la exclusión de nombres sin etiqueta inflan el resultado; ningún coste lo corrige.
- Se muestran 4 señales × 6 carteras × 6 escenarios de coste sin corrección por multiplicidad y con retornos mensuales autocorrelados por la señal; un intervalo del Sharpe que excluya el cero en una de estas celdas no es un contraste. Es descriptivo.
- Los costes son supuestos; el ITF real depende de la lista anual de la AEAT.

## Pregunta abierta para CV-11

El Sharpe del tercil alto largo del Ridge (0,60) frente al del largo-corto (0,08) indica que la ventaja del largo es casi toda exposición (beta o inclinación a baja volatilidad, que por sí sola da 0,53), no selección. CV-11 debería descomponerla frente a la equiponderada y a la baja volatilidad (regresión de los retornos de la cartera sobre ambas, con intervalo) antes de leer nada de estas cifras como contenido de la señal.
