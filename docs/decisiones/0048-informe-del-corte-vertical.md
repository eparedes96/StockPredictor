# ADR 0048: Informe del corte vertical y réplica a h365 (CV-11) (2026-11-29)
**Estado.** Aceptado por el coordinador (hilo CV-11); pendiente de revisión de Enrique. La decisión go/no-go 2 es de Enrique y no se toma aquí.

**Contexto.** CV-8 a CV-10 dejaron tres preguntas abiertas: el alfa de Ridge cae casi siempre en el borde de la rejilla, el backtest largo (Sharpe 0,60) contrasta con el largo-corto (0,08) y la baja volatilidad (0,53), y las 8 features son colineales con N_eff = 62.

**Decisión.** `stockpredictor report-vertical-cut` (`evaluation/reports.py`) genera `docs/informes/corte_vertical/informe.md` y `diagnosticos.json` leyendo runs ya hechos (CV-8, CV-9, CV-10), sin entrenar ni abrir el test final.
- **Réplica a h365:** mismo código con `--horizon 365`. Se ejecutaron LightGBM de prueba (CV-9, hash `b0f46180500413a5`; presupuesto h365: 2 de 6) y el backtest de CV-10 (no gasta trial). Resultados h90 reproducidos con el interim `868314d21ccc5158`, datasets `7b01f60ebc6048dd` y `3430092250d7d812` y el run de CV-10, con diferencia máxima 3e-15.
- **Alfa:** diagnóstico con las curvas internas de RankIC (solo train) y los coeficientes de `run.json`. No se amplía la rejilla (sería un hash nuevo con ganancia esperada de milésimas).
- **Exposición frente a selección:** regresión del exceso mensual del tercil alto largo del Ridge sobre la equiponderada contra el exceso de la baja volatilidad, bootstrap circular de bloques de 3 meses (2.000 réplicas, semilla 20261129). Se calcula sobre el **conjunto común** de filas (las cuatro señales no nulas) y, como sensibilidad, sobre el conjunto propio de cada señal (el de CV-10).
- **Colinealidad:** correlaciones agrupadas y por fecha, autovalores, número de condición y VIF por regresión.
- **Propuesta de go/no-go 2** en `docs/informes/corte_vertical/propuesta_go_no_go_2.md`, que el comando anexa al informe.

**Alternativas.** Ampliar la rejilla de alfa o fijar alfas para comparar RankIC de test (consume trial y mira el test de desarrollo para elegir); descomponer solo contra la equiponderada propia (infla el exceso del Ridge: la referencia incluye filas de warm-up que las baselines dejan en blanco).

**Consecuencias.**
- Hallazgo: la cartera larga del Ridge es sobre todo baja volatilidad (correlación de rangos 0,81 en h90 y 0,74 en h365; R² del exceso 0,83 y 0,71; α residual neto −0,4 % anual con IC que incluye cero en ambos). La brecha de CV-10 (0,60 frente a 0,26) quedaba inflada por la equiponderada de referencia; con el conjunto común es 0,57 frente a 0,33 bruto.
- Cualquier candidato futuro debe compararse contra baja volatilidad 60, no solo contra la equiponderada.
- Los diagnósticos son descriptivos, sin corrección por multiplicidad y con sesgo de supervivencia. El MDE no cambia: sigue en 0,114 (h90) y 0,233 a 0,284 (h365).
- No verificado: verificación de hashes en el PC y en Windows; ITF fuera de fuentes secundarias.
