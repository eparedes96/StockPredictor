# ADR 0053: Universo del Mercado Continuo por liquidez point-in-time (CO-1, 2026-11-30)
**Estado.** Aceptado por el coordinador (delegado); pendiente de revisión de Enrique.

**Contexto.** CO-0 (`docs/verificaciones.md`) no encontró composición histórica gratuita del Continuo. La regla 3 exige universo point-in-time; sin composición, la única vía mecánica es una regla datada. ADR 0036 ya medía la potencia con una regla de liquidez, pero solo con Yahoo y sin dejar el universo como artefacto reutilizable.

**Decisión.**
- **Regla.** Una empresa es elegible en la fecha `t` si tiene fila de precio ese día y la mediana móvil hacia atrás de 60 sesiones (mínimo 48) de `close_split_adjusted × volume` es ≥ 1 M€ nominales. Cantidades del ADR 0036, fijadas antes de ver ninguna métrica de modelo; no se ajustan. Está en `configs/indices/continuo.yaml` y un test la compara con las constantes del código. Es la regla de **pertenencia**; el filtro de coste del backtest (`preregistered.yaml`, media de 20 sesiones) mide operabilidad y no cambia.
- **Código.** `universe/continuo.py` (regla y diagnósticos) y `universe/continuo_build.py`; comando `stockpredictor build-continuo-universe --interim-dir ...`. Escribe `data/universe/continuo/eligible.parquet` (`company_id, date`) con manifiesto (sha256, commit, regla) y el informe `docs/informes/co1/informe.md`. `evaluation/continuo.py` importa la regla de aquí (una sola implementación).
- **Precios.** Interim ampliado `2a98502b6371a618`: instantáneas de Yahoo 2026-11-26, 2026-11-29, `continuo-2026-11-29` y `co1-2026-11-30` (3 emisores del IPP con símbolo nuevo: ARM, CMO, YTRM) más Bolsamanía 2026-11-28 solo para empresas sin serie de Yahoo (ADR 0035 y 0039). Bolsamanía **no trae volumen**: esas series nunca son elegibles (`no_volume_policy: not_eligible`). No se descargó más Bolsamanía: sin volumen no cambiaría el universo.
- **Etiqueta.** Todo resultado del Continuo lleva "sesgo de supervivencia reforzado" (mayor que el del IBEX: faltan las deslistadas sin precio gratuito, y la regla mira el volumen que dejó cada valor).
- **Cuantificación del sesgo.** El informe da por año: valores con precio, con volumen y elegibles; la captura de la regla sobre los miembros reales del IBEX (única composición conocida); las salidas con serie; y, del IPP (316 emisores candidatos), cuántos marcados como salida no tienen precio (22 de 39, 56 %, cota superior). El IPP no fecha la salida: no se reparte por año.

**Alternativas.** Esperar a una composición oficial (no hay fuente gratuita conocida); lista del Continuo de hoy (sesgo máximo; es el escenario `continuo` del ADR 0036); umbral por percentil de liquidez por fecha (evita la deriva nominal pero cambia la cantidad firmada y no se ve que sea mejor sin mirar métricas).

**Consecuencias.**
- CO-2 usa `eligible.parquet` como filtro `eligible` del panel (misma interfaz que `p1_0.run`).
- Cada cambio de regla o de interim es un universo nuevo y cuenta como hash nuevo (ADR 0050).
- El umbral es nominal: el universo de 2000 (16 valores) no es comparable en tamaño al de 2018 (57).
- Sin verificar: ajuste por splits del volumen de Yahoo y reutilización de tickers en las series nuevas.
