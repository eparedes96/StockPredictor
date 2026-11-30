# ADR 0049: Go/no-go 2 revisado: fundamentales, multihorizonte y Mercado Continuo (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (modo automático, 2026-11-30); pendiente de revisión de Enrique. Sustituye la decisión "A" de la fila del go/no-go 2 en `go_no_go.md` (ADR 0048). Plan: `/mnt/project-files/planes/fase2_senal/plan.md`.

**Contexto.** El go/no-go 2 se registró el 2026-11-30 como **A** (parar la investigación de señal y mantener el archivo de predicciones; informe del corte vertical, ADR 0048). El mismo día Enrique lo revierte y fija el orden: (1) fundamentales, "parte clave del plan"; (2) un sistema que mida a varios plazos (30 días, medio año, un año…); (3) el Mercado Continuo. El corte vertical dejó: RankIC +0,04 a +0,07 no concluyente (MDE 0,116 a h90 y 0,256 a h365 en el IBEX; 0,081 y 0,188 con el Continuo); la cartera larga del Ridge es de baja volatilidad (correlación de rangos 0,81; alfa residual ≈ −0,4 %/año con intervalo que incluye cero); 8 features de precio ≈ 3 factores.

**Decisión.** Se sigue la hoja de ruta de Enrique, en este orden: **FS** (fundamentales de la CNMV con `available_at`), **MH** (horizontes con roles, ADR 0050), **CO** (Continuo con universo definido por liquidez point-in-time). Condiciones declaradas antes de ver métricas de la fase:
1. Todo candidato se compara contra **baja volatilidad 60**, no contra la equiponderada, y contra el Ridge de 8 features de precio.
2. Presupuesto de hashes **acumulado** y corrección por familia (ADR 0050 y 0051).
3. Criterio de éxito y paradas pre-registrados (`configs/preregistered.yaml`, bloque `phase2_signal`, ADR 0051).
4. El test final **no se abre** hasta que un candidato supere a la referencia en el walk-forward.
5. El archivo semanal de predicciones continúa y añade h30 y h182 (MH-1).
6. Ningún resultado se presenta como poder predictivo si su MDE ≥ 0,08; lo mejor alcanzable se etiqueta "consistente, no confirmado".
7. **Presupuesto de esfuerzo en iteraciones de hilo, no en horas:** FS-1 admite como máximo 2 intentos de extractor antes de parar e informar (parada (a) del plan). `hours_budget_after_vertical_cut` queda documentado como "sustituido por presupuesto en iteraciones" (coordinador, 2026-11-30).
8. **MH-1 se adelanta a la ola 2** (desviación deliberada del orden de Enrique): cada semana sin archivar h30 y h182 son predicciones que no existirán nunca. No toca el modelado de fundamentales.
9. **FS-1 extrae todos los emisores del IPP** (449, incluidos desaparecidos), no solo el IBEX: coste marginal bajo y el Continuo lo necesita.
10. "Medio año" = **182 días naturales** (26 semanas).

**Alternativas.** A (parar y esperar al archivo; era la recomendada en el informe por ser lo más barato); C primero (Continuo); D (acortar el objetivo a h30).

**Consecuencias.**
- Reabre el código de modelado congelado por la opción A. Coste alto y sin garantía: los fundamentales no bajan el MDE (depende de N_eff, no del número de features), así que el resultado más probable es "no concluyente". La única evidencia sin sesgo de supervivencia sigue siendo el archivo hacia delante.
- Los fundamentales semestrales casan mal con h30 (no cambian entre dos fechas de decisión); si aportan algo se espera a h182 y h365, donde N_eff es menor. Se declara antes de mirar resultados.
- Lo no verificado hoy: trimestrales previas a 2021 en el IPP, versión original frente a reexpresada, acciones en circulación y cierres reales de Bolsamanía (verificaciones V1 a V4 en `docs/verificaciones.md`).
