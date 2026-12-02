# 0064 · Fundamentales por paquete (P-FUND de punta a punta)

**Estado:** aceptado por el coordinador (delegado) y ejecución aprobada por Enrique el 2026-12-01. Implementado (F-1 a F-5); equivalencia con el camino legado comprobada en `docs/informes/fundamentales_paquete/equivalencia.md`. Pendiente de revisión de Enrique.

**Contexto.** El ADR 0062 definió el perfil P-FUND y el validador lo evalúa, pero el flujo no lo consume: `export-legacy-package` solo convierte precios, `import-package` ignora `fundamentals_reported` y `build-dataset --fundamentals-dir` solo lee el interim legado de la CNMV. Además el contrato no trae `period_start`, que `transform/fundamentals.py` usa para la duración del periodo, ni la marca de entidad financiera (ADR 0025), que sale de `data/reference/financial_entities.csv`. Ni `build-dataset --fundamentals-dir` ni `ablation-fundamentals` pasan por la compuerta.

**Decisión.**
- **`period_start`** (columna `fundamentals_reported`): opcional al cargar. Si falta, la ingesta la deriva de `period_end` y `period_type` (`half_year` = 6 meses, `year` = 12, contados hasta `period_end` incluido) y marca `period_start_derived = true` (columna que completa el sistema). Si se aporta, se valida: `period_start < period_end` es error; una duración fuera de lo habitual (half_year 170-195 días, year 355-375) es aviso, porque hay ejercicios irregulares reales (27 filas de 272 días en el interim de la CNMV).
- **`companies.is_financial`** (booleana, nullable en el esquema): obligatoria de hecho desde P-FUND. Una empresa con cifras en `fundamentals_reported` y `is_financial` vacío es error de L3. Un aviso de L3 marca la incoherencia con los conceptos `not_applicable` (banca y seguros no tienen ingresos, caja, deuda financiera, flujo operativo ni amortización comparables).
- **Sin tabla `fundamentals_filings` en el contrato.** La alineación no la usa; `first_pub` del informe de cobertura sale de `min(available_at)`.
- **Contrato v1 sin cambio de versión.** Las dos columnas nuevas son derivables u opcionales, y no hay paquetes reales persistidos con la forma anterior (el del IBEX se regenera con `export-legacy-package`).
- **Adaptador** (F-3): `import-package` escribe también un interim de fundamentales en `data/interim/fundamentals/<hash>/` (mismo formato que el legado, con `source_package_hash`) si el paquete trae `fundamentals_reported` y el veredicto alcanza P-FUND. `available_at_source` admite `package`; `issuer_code`, `taxonomy` y `source_filing_id` (que el interim legado exige y el contrato de entrada no tiene) se rellenan con `package` o con una clave sintética, sin tocar valores, versiones ni fechas. La carpeta de salida es `data/interim/fundamentals/<hash>/` con `source_package_hash` en el manifiesto; el hash se deriva del `package_hash` y de la versión del adaptador.
- **Compuerta** (F-4): `build-dataset --fundamentals-dir` exige veredicto de uso `train` con P-FUND alcanzado y enlace paquete ↔ interim de fundamentales (o `--legacy-no-gate`, anotado); el veredicto debe haber alcanzado P-FUND y el `source_package_hash` del interim debe coincidir con el `package_hash` validado. `build-dataset` anota `fundamentals.gate` en el manifiesto del dataset; `ablation-fundamentals` rechaza un dataset cuya tabla de fundamentales no lo lleve (o usa `--legacy-no-gate`, anotado).
- **Criterio de aceptación:** convertir el interim de la CNMV a paquete, importarlo y obtener la misma tabla de fundamentales del dataset que con `--fundamentals-dir` legado.
- **Fuera de alcance:** trimestral (`period_type` sigue en `half_year` y `year`), conceptos nuevos, P-VAL, inferencia con fundamentales (el veredicto de `infer` sigue devolviendo P-TECH; se anota en `docs/limitaciones.md`).

**Alternativas.** `period_start` obligatoria (más fricción para quien carga a mano); derivar `is_financial` de `sector` (opcional y con fecha de vigencia); añadir `fundamentals_filings` (la alineación no la necesita); subir la versión del contrato (rompería veredictos sin necesidad).

**Consecuencias.**
- Los fundamentales entran por el mismo camino manual que los precios y quedan bajo compuerta.
- El paquete de la CNMV no conserva `issuer_code`, `taxonomy` ni `source_filing_id`; quedan en el manifiesto del interim legado de origen.
- Una carga manual con periodos irregulares debe aportar `period_start`.
