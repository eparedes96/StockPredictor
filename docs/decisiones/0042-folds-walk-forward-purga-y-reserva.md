# ADR 0042: Folds walk-forward, purga y reserva global (CV-6) (2026-11-29)
**Estado.** Aceptado por el coordinador (hilo CV-6); pendiente de revisión de Enrique.

**Contexto.** CV-8 entrena Ridge por fold. El mecanismo que impide la fuga entre train, test y bloque reservado debe existir y estar probado antes (ADR 0008, 0021, 0038). Cantidades firmadas: train mínimo 8 años, test 1 año, paso 12 meses, embargo 5 sesiones, reserva 3 años.

**Decisión.** `training/folds.py`:
- Trabaja sobre la tabla de fechas de decisión (`decision_table`, una fila por fecha). Ventana expansiva.
- El primer fold usa los límites de P1-0 (`windows.oos_bounds`), así el plan reproduce sus cifras (primer test 2008-04-11 a h90 y 2009-01-30 a h365 con los datos 2000-2026).
- Bloques de test de `min_test_years` que avanzan `step_months`; el último absorbe las fechas de desarrollo restantes (nunca hay un bloque menor que el mínimo). Un bloque cuenta como completo si su fin cae a menos de un hueco entre fechas de decisión del último dato de desarrollo.
- Purga: train de cada fold = fechas cuyo `exit_si + embargo_sessions` es menor que la primera sesión del bloque de test. Las fechas sin etiqueta madura no entran en train ni test.
- Reserva: fechas desde `último dato − final_test_years` quedan fuera de todo; además, toda etiqueta de desarrollo termina antes de la reserva menos el embargo.
- `check_fold` (se ejecuta al construir cada fold) lanza `FoldLeakageError` ante solape train/test, purga insuficiente o fechas reservadas.
- `inner_splits`: validación interna expansiva con la misma purga y el mismo control de reserva, para el alfa de Ridge. **Cantidad estructural nueva, no preregistrada:** `n_splits = 3` en `configs/validation.yaml` (el train se parte en 4 tramos; el primero solo entrena). Se fija antes de ver ninguna métrica; cambiarla es hash de configuración nuevo.
- `fit_fold`: contrato de transformadores con estado (`fit` solo con filas de train del fold).
- `fold_n_eff`, `fold_subsamples` (reutiliza `windows.n_eff` y `subsample_indices`), `plan_table` y `render_diagram`.
- `training/test_access.py`: registro de accesos en `experiments/test_access_log.csv`, una consulta por candidato (hash, universo, horizonte), recuento de hashes y deflactor Bonferroni. **El test final no se abre en el corte vertical:** `register_test_access` falla con `FinalTestClosed` mientras `allowed` sea falso (`final_test_allowed` lee el pre-registro).

**Alternativas.** Bloque final parcial como fold propio (queda un fold casi sin fechas); recortar el último bloque (tira datos); purga contra la primera fecha de test en vez de la primera sesión del bloque (menos estricta); `inner_splits` aleatorios (prohibido).

**Consecuencias.** **La evaluación agrupa las predicciones de todos los folds** (el N_eff por fold es 4 a h90 y 1 a h365; nada se interpreta por fold). `inner.n_splits` se queda en `validation.yaml` y no se añade a `preregistered.yaml` para no reabrir el archivo firmado (ADR 0038). Con los datos de P1-0: 15 folds a h90 y 13 a h365 (no ≈15 en ambos como decía el ADR 0038), con N_eff por fold de 4 y 1: ningún estadístico por fold es interpretable y CV-7/CV-8 deben evaluar agrupando todos los folds. Diagrama y tabla en `docs/informes/cv6/plan_de_folds.md` (calendario sintético, no precios). A h365 la purga deja cerca de un año sin usar entre train y test. Lo no verificado: que tres tramos internos sean adecuados (no se pretende que lo sean).
