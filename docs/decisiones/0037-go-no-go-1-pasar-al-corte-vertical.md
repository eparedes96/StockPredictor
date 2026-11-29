# ADR 0037: Go/no-go 1: pasar al corte vertical con potencia no concluyente (2026-11-29)
**Estado.** Aceptado por el coordinador por delegación de Enrique (modo automático, 2026-11-29); pendiente de revisión de Enrique.

**Contexto.** P1-0 midió la potencia solo con precios (`docs/informes/p1_0/informe.md`, ADR 0034) y el hilo del Mercado Continuo la reevaluó con más nombres (`docs/informes/continuo/informe.md`, ADR 0036). Cifras medidas, con sesgo de supervivencia:

| Universo | Horizonte | N_eff | MDE (RankIC) | Cota con infinitos nombres | Veces N_eff para MDE 0,05 |
|---|---|---|---|---|---|
| IBEX | h90 | 62 | 0,116 | ~0,093 | ~5 (322 nec. frente a 62) |
| IBEX | h365 | 13 | 0,256 | ~0,208 | ~23 |
| Continuo | h90 | 62 | 0,081 (0,107 solo líquidas) | ~0,071 | |
| Continuo | h365 | 13 | 0,188 (0,227 solo líquidas) | ~0,171 | |

La historia anterior a 2006 no tiene fuente gratuita utilizable (`planes/fuentes/precios_pre2006_informe_parcial.md`: el PDF de BME solo llega a 2021, Investing devuelve 403 de Cloudflare, Infobolsa y Wayback no respondieron). Bolsamanía cubre desde 2006-11-30 (ADR 0035). El efecto de interés es 0,05 de RankIC (ADR 0019).

**Decisión.**
1. **Go/no-go 1 = B: pasar al corte vertical** (ADR 0027) aunque la potencia sea insuficiente. La razón no es que se espere detectar señal: es que el corte vertical valida el pipeline de punta a punta (alineación, purga, costes, inferencia) y deja el archivo de predicciones en marcha, que es la única fuente de evidencia que crece sola.
2. **Regla del ADR 0027 aplicada.** El MDE a h90 con el Continuo (0,081 y 0,107) sigue por encima de 0,05, y a h365 (0,188 y 0,227) también. Por tanto **el IBEX pasa a universo de validación técnica a h90 y a h365**. Consecuencias: (a) todo resultado se etiqueta "no concluyente por diseño" y "con sesgo de supervivencia"; (b) ningún RankIC de este universo se presenta como evidencia de poder predictivo ni se usa para elegir entre modelos con criterio estadístico; solo comprueba que el pipeline funciona (recupera señales sintéticas, no inventa la ausente, no filtra futuro); (c) el criterio técnico de cierre de P6 (ADR 0019) se mantiene.
3. **Universo del corte vertical: IBEX 35 con composición histórica de BME** (ADR 0032), precios de Yahoo (adj_close) más Bolsamanía para las salidas sin Yahoo (ADR 0033, 0035). El Mercado Continuo no entra como universo de resultados (sesgo de supervivencia mayor y sin composición histórica, ADR 0036); queda como análisis de potencia.
4. **Paper trading como fuente de evidencia.** Las predicciones hacia delante se archivan desde el primer baseline (P7.4 mínimo, ADR 0027) y se evalúan al madurar (≈90 días la primera de h90). Es lo único que aporta observaciones fuera de la muestra sin sesgo de supervivencia.
5. **Pre-2006 no bloquea.** Se deja como mejora futura y se reabre solo si aparece una fuente gratuita verificada. Registrado en `mejoras_futuras.md`.
6. **Presupuesto de horas.** Sigue sin fijar (`hours_budget_after_p1_0 = null` en `configs/preregistered.yaml`); lo fija Enrique. Se pide a Enrique, sin bloquear el trabajo, antes de empezar el bloque de fundamentales.

**Alternativas.**
- *No-go / parar.* Descartada: pararía el pipeline sin aprender nada sobre su corrección técnica, y el MDE a h90 con más historia futura baja solo con tiempo.
- *Ampliar a F2 (Nasdaq-100) ya.* Descartada: F2 es ampliación de datos que comparte ciclo con F1, no evidencia independiente (decisión v3, 6), y añade coste de extracción antes de validar el pipeline con un mercado.
- *Fundamentales de CNMV antes del corte vertical.* Descartada por el ADR 0027: meses de trabajo manual sin saber si la muestra permite detectar algo.
- *Tratar el Continuo como universo principal.* Descartada: baja el MDE a h90 a 0,081 pero con una parte atribuible al sesgo de supervivencia, sin composición histórica y sin llegar a 0,05.

**Consecuencias.**
- `docs/decisiones/go_no_go.md` registra el hito 1.
- Siguiente paso: plan del corte vertical en fases acotadas (`planes/corte_vertical/plan.md`), un hilo y un PR por fase.
- Go/no-go 2 tras el corte vertical: decide si se construye el bloque de fundamentales (P1b) y si F2 se abre como ampliación técnica.
- Lo que haría cambiar la decisión: una fuente gratuita verificada de precios anteriores a 2006, o evidencia de que el MDE medido está mal calculado (revisión por una persona con experiencia en factores, pendiente, `pendientes.md` punto 10).
