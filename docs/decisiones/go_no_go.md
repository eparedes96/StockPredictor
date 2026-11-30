# Registro de go/no-go (ADR 0027)
Se dispara por hito, no por fecha. Enrique fija el presupuesto de horas en el primero.

| Hito | Fecha | MDE medido (h90 / h365) | Presupuesto de horas | Decisión | Quién |
|---|---|---|---|---|---|
| Go/no-go 1: tras P1-0 | 2026-11-29 | IBEX 0,116 / 0,256; Continuo 0,081 / 0,188 (líquidas 0,107 / 0,227); objetivo 0,05, no alcanzado | Sin fijar (lo fija Enrique; no bloquea el corte vertical) | **B: pasar al corte vertical** con potencia no concluyente; IBEX pasa a universo de validación técnica (regla ADR 0027); todo "con sesgo de supervivencia"; archivo de predicciones hacia delante. Ver ADR 0037 | Coordinador, por delegación de Enrique |
| Go/no-go 2: tras el corte vertical | 2026-11-30 | h90 0,114 / h365 0,233 a 0,284 (sin cambios) | Sin fijar | **A: parar la investigación de señal y mantener el archivo de predicciones.** Se congela el código de modelado; se revisa con etiquetas maduras (primeras h90 desde marzo de 2027). Opciones y evidencia en `docs/informes/corte_vertical/informe.md` (ADR 0048) | Enrique (2026-11-30) |
| Go/no-go 2 revisado | 2026-11-30 | Sin cambios (h90 0,114 / h365 0,233 a 0,284) | Sustituido por presupuesto en iteraciones de hilo (FS-1 ≤ 2 intentos de extractor); horas sin fijar | **Revierte A.** Hoja de ruta de Enrique: fundamentales → multihorizonte (30, 182, 90, 365) → Continuo, con referencia baja volatilidad 60, presupuesto de hashes acumulado y criterio de éxito pre-registrado. Ver ADR 0049, 0050 y 0051 | Enrique (2026-11-30), registrado por el coordinador |
