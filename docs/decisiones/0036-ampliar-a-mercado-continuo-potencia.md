# ADR 0036: Medir la potencia al ampliar el IBEX al Mercado Continuo (2026-11-29)
**Estado.** Aceptado por el coordinador (hilo "Medir la ganancia del Mercado Continuo"); pendiente de revisión de Enrique.

**Contexto.** P1-0 (ADR 0027, 0034) dejó el IBEX en "no concluyente por diseño": MDE 0,116 a h90 y 0,256 a h365 frente a 0,05. La regla del go/no-go 1 dice que, si el Continuo no baja el MDE a h90 a ≤ 0,05, el IBEX pasa a universo de validación técnica. Hacía falta el número real.

**Decisión.**
- **Universo.** Lista actual del Mercado Continuo (122 nombres, `bolsamania.com/megabolsa/mercado/MERCADO-CONTINUO`, 2026-11-29) resuelta a tickers de Yahoo (`data/reference/continuo_tickers.csv`: 80 por la búsqueda de Yahoo y 42 por código candidato; 5 dan 404). Pertenencia = vida con precio en Yahoo (no hay composición histórica gratuita del Continuo; no verificado que exista).
- **Tres universos con el mismo código de P1-0** (`evaluation/continuo.py`, `report-continuo`): `ibex` (control), `continuo` y `continuo_liquido` (mediana de 60 sesiones de precio × volumen ≥ 1 M€, umbral fijado antes de ver métricas). `build_panel` y `p1_0.run` aceptan un filtro `eligible` y la mediana `y_med` se calcula sobre el universo filtrado.
- **Solo Yahoo.** Antes y después con la misma fuente; Bolsamanía queda fuera para no mezclar `adj_close` con `close_only`.
- **Descomposición.** σ del RankIC = σ azar (ruido del corte transversal, permutación) ⊕ σ régimen. Añadir nombres solo baja σ azar; se reporta también el MDE con infinitos nombres como cota (extrapolación, no medida).

**Alternativas.** Esperar a tener composición histórica del Continuo (no existe fuente conocida); usar Bolsamanía para los 122 (sin `adj_close`, desde 2006-11-30, no sirve para dividendos).

**Resultado (informe en `docs/informes/continuo/informe.md`).** MDE titular: h90 0,116 → 0,081 (todo el Continuo) o 0,107 (líquidas); h365 0,256 → 0,188 o 0,227. Ninguna variante llega a 0,05; la cota con infinitos nombres es ~0,07 (h90) y ~0,17 (h365). N_eff no cambia (62 y 13).

**Consecuencias.**
- La regla del ADR 0027 (IBEX como universo de validación técnica si el MDE a h90 sigue > 0,05) **no se aplica todavía**: Enrique decide junto con el resultado de los precios anteriores a 2006.
- El sesgo de supervivencia del universo `continuo` es mayor que el del IBEX; los RankIC medios que salen en él (hasta +0,10) no se interpretan como señal.
- Subir N_eff exige más historia o mercados con ciclo distinto; la historia anterior a 2006 se estudia aparte.
