# ADR 0056: Alineación point-in-time de fundamentales (FS-3) (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. No cambia ninguna cantidad firmada en el ADR 0051.

**Contexto.** FS-2 (ADR 0055) dejó `fundamentals_reported` (versiones, estados de nulo, dos ámbitos) y `fundamentals_filings`. Falta la capa que decide qué cifra conocía el mercado en cada fecha (reglas 1 y 2), con la lógica as-of aislada en `transform/`.

**Decisión** (`src/stockpredictor/transform/fundamentals.py`, `align_fundamentals`).
- **Sesión siguiente.** `available_at` no trae hora: una cifra vale desde la primera sesión **estrictamente posterior** a su fecha (`effective_date`), sobre el calendario completo de sesiones del mercado (no las fechas de decisión).
- **Versión conocida en cada fecha (ADR 0009).** Una versión entra desde su propio `effective_date`; la anterior sigue vigente antes. La nota de FS-2 hablaba de "usar la primera publicación": se interpreta como diagnóstico (`version_policy="first_release"`), no como valor de entrenamiento, porque usar la primera versión tras conocer la reexpresión descartaría información ya pública.
- **Fotografías por evento.** Para cada fecha efectiva de una (empresa, ámbito) se reconstruye la fotografía (última versión conocida de cada periodo y concepto) y se calcula todo sobre ella; el panel recibe el resultado con `join_asof` hacia atrás por empresa. No hay ninguna unión por `period_end`.
- **Informe ancla.** El de `period_end` más reciente entre los conocidos. TTM: ancla anual = cifra anual; ancla semestral = anual previo + semestre actual − mismo semestre previo, solo si los tres existen y duran 6 o 12 meses (ADR 0004: periodos casados por meses de calendario). Si no, `NaN` y `insufficient_history`. También se entrega el TTM de un año antes (`*_ttm_1y_ago`, para crecimiento) y los saldos al cierre, seis y doce meses antes (`*_t0`, `_t6`, `_t12`, para medias de balance); FS-4 construye los ratios.
- **Ámbito.** Consolidado si tiene informe vigente; si no, individual (`scope_fallback`). Los ámbitos no se mezclan dentro de una fila.
- **Obsolescencia.** `days_since_report > max_staleness_days` (400, ADR 0051, leído de `preregistered.yaml` con `load_params`) anula los valores con estado `stale`; `days_since_report` se entrega siempre.
- **Estados** por cantidad: `ok`, `not_applicable`, `not_reported`, `extraction_error`, `insufficient_history`, `stale`. Prioridad si un TTM combina varios: `not_applicable`, `insufficient_history`, `extraction_error`, `not_reported`.
- **Retraso conservador.** Ya aplicado en el interim (`available_at_estimated`; hoy 122 días, p95 observado 60). Esta capa no inventa fechas; las filas de prueba se rechazan salvo `allow_test_data`.
- **Emisores:** se añaden Elecnor y Adolfo Domínguez a `cnmv_issuers.csv` (nuevo interim `e355915005744793`, mismo código; el IBEX no cambia: ninguno es miembro). Abanca no cotiza. La copia de `raw` compartida se completó con los ficheros de Adolfo Domínguez (FS-1, sha256 verificado).
- **Cobertura medida** (`stockpredictor report-fundamentals-alignment`, `docs/informes/fs3/coverage_report.md`), sin modificar `max_staleness_days`.

**Alternativas.** Unir por `period_end` más un retraso fijo (mezcla informes sin publicar); usar siempre la primera versión (descarta reexpresiones ya públicas); desacumular semestres (el TTM de ADR 0004 no lo necesita); rellenar el ámbito por concepto (mezcla bases contables en un ratio).

**Consecuencias.**
- Tests en `tests/leakage/test_fundamentals_leakage.py` (futuro no altera el pasado, sesión siguiente, reexpresión posterior, informe publicado tarde, control positivo de la fuga por `period_end`) y `tests/unit/test_transform_fundamentals.py`.
- No toca precios ni dataset: el hash del corte vertical y el informe de P1-0 no cambian (la suite completa los cubre).
- La versión conocida mezcla componentes de informes distintos en un mismo TTM; es lo que se conocía, no una serie homogénea. Diferencia con la primera publicación medida en `coverage_report.md`.
- Límites en `docs/limitaciones.md` ("Alineación de fundamentales").
