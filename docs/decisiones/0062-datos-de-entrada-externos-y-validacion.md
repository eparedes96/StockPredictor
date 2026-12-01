# ADR 0062: Datos de entrada externos y capa de validación (2026-12-01)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-12-01); pendiente de revisión de Enrique. Los umbrales marcados `proposed_signed` en `configs/input_profiles.yaml` los firma el coordinador por delegación, antes de usar ningún dato real con ellos y sin mirar métricas de modelo (ADR 0020).

**Contexto.** Los extractores por proveedor (Yahoo, Bolsamanía, CNMV, BME, Wikipedia) sirvieron para construir y probar el pipeline con el IBEX. No escalan: no puede haber un extractor por índice, empresa o proveedor. Enrique decide que la extracción sale del núcleo, que el núcleo define qué datos necesita y que la verificación es sólida. Si la extracción automática no da calidad, la carga manual de CSV o Parquet es el camino principal. Las reglas 1 a 4 del `CLAUDE.md` no cambian.

**Decisión.**
- **Paquete de entrada** por mercado: carpeta con `manifest.json` y tablas Parquet o CSV (CSV con tipos explícitos y paso de ingesta; el validador solo lee Parquet). `INPUT_SCHEMA_VERSION = "1"` en `quality/input_spec.py`, única fuente de verdad de tablas, columnas, perfiles y niveles (obligatorio, recomendado, opcional).
- **Perfiles acumulativos:** P-TECH (membresía, empresas, precios), P-FUND (+ fundamentales con `available_at`), P-VAL (+ cierres reales verificados y acciones en circulación).
- **Manifiesto:** versión del contrato, `as_of`, mercado, índice, divisa, `calendar_id`, SHA-256 por tabla y declaración de procedencia (composición reconstruida, origen de `available_at`, existencia de `close_raw` verificado).
- **Validación en seis niveles** (L0 paquete, L1 esquema, L2 integridad, L3 coherencia entre tablas, L4 point-in-time y saltos, L5 aptitud) con el comando independiente `stockpredictor validate-input --use train|infer`. Veredicto por tabla, perfil y uso: APTO, APTO CON ETIQUETA, EXPLORATORIO o NO APTO. El informe lista lo que no se puede comprobar (autenticidad de `available_at`, completitud de la composición).
- **"Apto con etiqueta" permite resultados definitivos** solo si las etiquetas (sesgo de supervivencia, fechas estimadas, sin versiones point-in-time) aparecen en cada métrica y en cada informe.
- **Rechazo duro, no umbral:** dato real sin `available_at`; `available_at` anterior a `period_end` o posterior a `as_of`; fecha inventada sin `is_test_data`; ticker como identidad.
- **Umbrales:** `configs/input_profiles.yaml`, con `origin` por cantidad. Los `preregistered` se copian de `preregistered.yaml` y un test comprueba que coinciden. N_eff, MDE y etiqueta (ADR 0019) se informan, no bloquean.
- **Compuerta (VI-6):** `build-dataset`, entrenamiento e inferencia exigen un veredicto compatible con el hash del paquete; cada run guarda el hash del veredicto.
- **Carga manual como camino principal:** plantillas CSV con guía por tabla, errores con fichero, fila, columna, valor visto y corrección, y paquetes por partes.
- **Contratos existentes:** los de `quality/schemas.py` no cambian en VI-0. Mencionan fuentes concretas (`PRICE_SOURCES = yahoo, bolsamania`; `cnmv_detail` en `available_at_source`), así que VI-2 los generaliza con versión de contrato nueva (`source = manual` y origen declarado) y mantiene la compatibilidad con los interim actuales.
- **Extractores:** se marcan como productores de referencia legados (VI-7). No se borran ni se mueven.
- La extracción con APIs integrada queda como mejora futura, "muy a futuro" (`mejoras_futuras.md`).

**Alternativas.** Un extractor por mercado (no escala); aceptar solo paquetes perfectos (deja el sistema sin datos); validar solo el esquema (no ve saltos ni fechas implausibles); borrar los extractores (se pierde el caso de aceptación y la trazabilidad de los datos actuales).

**Consecuencias.**
- Quien carga datos debe traer composición con bajas y fundamentales con fecha real. El sistema dice si el paquete es consistente, no si es verdadero; por eso los puntos de verificación independientes son muy recomendables.
- Sigue siendo obligatorio etiquetar "con sesgo de supervivencia" mientras falten bajas o sus precios.
- Hasta VI-6 el pipeline actual sigue leyendo los interim sin compuerta.
- Cambiar un umbral firmado o el contrato exige ADR nuevo.

**Actualización VI-2 (2026-12-01).** Los contratos de nivel L1 del paquete viven en `quality/input_schemas.py` (pandera.polars, independientes de proveedor: `source` es texto libre). Los de `quality/schemas.py` no cambian. `stockpredictor validate-input --package <dir>` ejecuta L0 (hashes, versión, perfil, procedencia), L1 (esquema y dominios) y L2 (claves, intervalos de membresía, versiones de fundamentales, ticker como identidad); L2 no corre sobre una tabla con el esquema roto. `available_at` anterior a `period_end` es error de esquema (regla 1). El veredicto llega en VI-5.

**Actualización VI-3 (2026-12-01).** L3 (`validation/checks_l3.py`) comprueba la coherencia entre tablas: identidades desconocidas, barras fuera de sesión, sesiones sin ninguna barra, huecos de más de `max_consecutive_missing_sessions` sesiones por empresa, precios fuera de la vida de cotización, miembros y bajas sin precios, eventos fuera del rango de precios y divisa de fundamentales. Además calcula las métricas de cobertura que L5 compara con los umbrales (fechas con membresía, miembros-fecha con precio, elegibles por fecha, bajas con precios). Sin tabla `calendar` las sesiones se deducen de los precios y se avisa. L3 no corre si falta un error previo en membresía o precios.
