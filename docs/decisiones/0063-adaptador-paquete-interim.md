# 0063 · Adaptador paquete → interim (VI-8)

**Estado:** aceptado por el coordinador (delegado), pendiente de revisión de Enrique. 2026-12-01.

**Contexto.** El ADR 0062 creó el contrato de entrada, el validador y la compuerta, pero `build-dataset`, `train-eval` y `predict-baselines` seguían leyendo el interim que producen los extractores de Yahoo y Bolsamanía y la membresía de `data/reference` del IBEX. Un paquete cargado a mano no podía alimentar el entrenamiento, y el objetivo de Enrique (carga manual como camino principal) no se cumplía. Los contratos del interim (`quality/schemas.py`) limitaban `source` a `yahoo` y `bolsamania`, y `event_source` a tres valores de extractor.

**Decisión.**
- `stockpredictor import-package --package <paquete ingerido> [--out data/interim/prices]` convierte el paquete en un interim del mismo formato (`prices_daily`, `price_adjustment_events`) más `membership_intervals.parquet`. El hash del interim se deriva del `package_hash`, de la versión del adaptador y de los parámetros; el manifiesto guarda `source_package_hash` y `universe` (índice, mercado, divisa, primera fecha de precios).
- Se amplían los contratos: `PRICE_SOURCES` admite `package` y `EVENT_SOURCES` admite `package_event`; `close_raw` puede venir de `bolsamania` o `package` (`RAW_CLOSE_SOURCES`). En el interim, `source` es siempre `package`; el proveedor real queda en el manifiesto del paquete. Es una ampliación: no cambia `SCHEMA_VERSION` ni invalida interims existentes.
- Los eventos se derivan con el mismo `derive_events` de CV-1 (escalones del cociente, saltos del cierre, clasificación contra los splits y dividendos declarados). No hay otra lógica de eventos.
- La membresía del paquete (`valid_to` inclusivo) se convierte a intervalos `[valid_from, valid_to)` y es la que usa `build-dataset` cuando el interim viene de un paquete; `--universe` se deduce del manifiesto del interim (y se rechaza si contradice). Para un interim de extractores nada cambia.
- La compuerta acepta dos enlaces: el paquete declara el interim del que salió (`source_interim_hash`, `export-legacy-package`) o el interim declara el paquete del que salió (`source_package_hash`, `import-package`). Un veredicto de otro paquete se rechaza.
- El adaptador rechaza paquetes con errores L0, de prueba (`is_test_data`, regla 9) o sin precios o membresía. La aptitud la decide el validador, no el adaptador.

**Alternativas.** Reescribir `build-dataset` para leer el paquete directamente (duplica la lectura de precios y eventos, y rompe el principio de un solo código para entrenar e inferir); inventar un `source` por proveedor manual (el contrato dependería de cada proveedor, justo lo que se evita); no ampliar los contratos y falsear `source = yahoo` (mentiría sobre el origen).

**Consecuencias.**
- Un mercado nuevo entra sin extractores: plantilla → `ingest-input` → `validate-input --out` → `import-package` → `build-dataset --verdict` → `train-eval`. Prueba de aceptación: un paquete sintético de un índice ficticio (`fictx`) recorre todo el camino en `tests/unit/test_input_gate.py`.
- El paquete sintético de la prueba se declara real (`is_test_data = false`) solo dentro de la prueba, en un directorio temporal; un paquete de prueba no pasa la compuerta ni el adaptador.
- Límites que siguen: `companies`, fundamentales y `shares_outstanding` del paquete aún no pasan al interim (el modelo de F1 solo usa precios); `train-eval` escribe la divisa `EUR` y el calendario `BME` fijos en el registro del modelo; las cantidades pre-registradas (train mínimo, ventanas) se calibraron con el IBEX y no se recalibran por mercado; un índice nuevo no tiene `exit_events` ni revisión de saltos propios (las de `data/reference` son del IBEX). El resultado de un mercado nuevo lleva las etiquetas del veredicto.
