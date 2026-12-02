# Equivalencia del camino por paquete con el camino legado (F-5, ADR 0064)

Fecha de la prueba: 2026-12-01. Prueba manual (no está en CI: usa datos reales locales).

## Qué se comparó
- **Camino legado:** interim CNMV `e355915005744793` (`fundamentals_reported.parquet`) → `dataset/fundamentals.build_table`.
- **Camino por paquete:** el mismo interim CNMV → `export-legacy-package --profile P-FUND --fundamentals-dir` → paquete `873df7af…` → `import-package`-fundamentales (`import_fundamentals`) → `build_table`.
- Dataset: IBEX 35, h90, `61305fd410c7e3df`; precios interim `143fa5ab0f3395d1`; mismos parámetros, mismos nombres financieros y mismo mínimo de empresas (10).

## Resultado
- Filas de fundamentales: legado 40.644 (incluye empresas fuera del índice), paquete 39.560 (solo empresas de `companies`).
- Tabla del dataset (clave empresa, fecha): **49.062 filas en ambos caminos, idénticas** (`DataFrame.equals` tras ordenar por clave, todas las columnas).
- Las 1.084 filas que el paquete no trae son de empresas que no están en el dataset, por eso no cambian la tabla.

## Qué no se probó
- No se ha reejecutado `ablation-fundamentals` con el paquete: gastaría hashes del presupuesto pre-registrado (ADR 0051), y la tabla del dataset ya es idéntica, que es la única entrada que cambia. Si se quiere confirmar con las métricas, hay que decidirlo por separado.
- Solo IBEX 35; el Continuo (131 empresas, 2 con fundamentales) no se ha convertido.

## Cobertura en CI
`tests/unit/test_input_gate.py::test_fundamentals_package_reaches_dataset_table_through_gate` recorre con datos sintéticos paquete P-FUND → veredicto → interim → `build-dataset --fundamentals-dir` y comprueba que la puerta rechaza un interim de otro paquete.
