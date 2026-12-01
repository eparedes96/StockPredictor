# Datos de referencia (tablas manuales versionadas)
Única carpeta de `data/` que entra en git, y solo `*.csv` y este README. Cada fila lleva **fuente** (`source`, `source_ref`, `source_date`) y `confidence`; lo que se haya revisado a mano, `reviewed`. Salvo las del IBEX 35 (ver abajo), están **vacías, solo con cabecera**.

**Cabeceras propuestas**: salen de lo que describen los planes (P1, P2, P5), no de datos reales; se ajustan al implementar los contratos (`quality/`). El nombre y los valores siguen el glosario de `docs/convenciones.md`.

| Archivo | Para qué | Plan |
|---|---|---|
| `bme_code_map.csv` | Mapeo de códigos BME a `company_id` y revisión de cambios de código (un cambio de código no es una salida) | P1 T1.1, P2 P2.12 |
| `index_membership/ibex35.csv` | Composición histórica: empresa, índice, intervalo, fechas de anuncio y efectiva. Un CSV por índice | P1, P2 8a, P8 |
| `yahoo_tickers.csv` | Ticker de Yahoo por `company_id` (`candidate` hasta descarga real), con tickers reutilizados conocidos (ADR 0033) | P1 T1.3 |
| `exit_events.csv` | Salidas del índice: última fecha con precio, motivo (expropiación, liquidación, absorción...) y resolución | P2 46a, P5a.2 |
| `cnmv_issuers.csv` | Emisor del IPP de la CNMV (`CIF#tipo`) → `company_id`, por cotejo de nombre y sin revisar; varios emisores pueden dar el mismo `company_id` (sucesiones). Revisado en FS-2 (`reviewed = true`: nombre del emisor frente a la empresa, sin fuente externa). Lo usan el informe de cobertura de FS-1 y el interim de fundamentales | FS-1, FS-2 |
| `price_jump_review.csv` | Revisión manual de saltos candidatos a evento corporativo, empresa por empresa. Se une por `company_id` y `date`; solo las filas con `confirmed = true` cambian la clasificación del evento (ADR 0039) | P2 46a |
| `statutory_tax_rates.csv` | Tasas legales por país y año para el ROIC (con fuente citada) | P4 25a |
| `ipp_issuers.csv` | Emisores del IPP de la CNMV (437 filas, 2026-11-30) con categoría, símbolo de Yahoo y cobertura de Bolsamanía como cota inferior (CO-0). Es una lista de candidatos, no una composición con fechas | CO-0, CO-1 |
| `taxonomy_concept_map.csv` | Mapeo concepto → campo canónico por taxonomía, ámbito y signo (CNMV; 140 filas; generado por `tools/taxonomy/build_concept_map.py`, ADR 0055) | P2 24a, FS-2 |
| `financial_entities.csv` | Bancos y aseguradoras (conjunto propio de features, ADR 0051); el interim de fundamentales falla si un emisor EN/SE no está aquí | FS-2 |

**Estado del IBEX 35 (ADR 0032).** Cada fuente (URL, fecha, sha256) está en `sources_manifest.csv`; `ibex35_initial_cnmv.csv` recoge la lista inicial del CNMV; `ibex_crosscheck.py` contrasta el mapa con Wikipedia y marca `reviewed = true` solo si coinciden dos fuentes (ver el ADR). `index_membership/ibex35_events.csv` (311 filas: 35 miembros iniciales, altas y bajas del PDF), `bme_code_map.csv` (134 filas: 103 verificadas con dos fuentes, 7 sin identificar, 32 pendientes), `bme_code_changes.csv` (14 cambios) e `index_membership/ibex35.csv` (intervalos derivados; `valid_to` exclusivo, vacío = vigente). Fuente: `bme_composicion_ibex35.pdf` (sha256 `5c028420d39c9d6e2205fa88d15627865dc217de867bc86987ca8f9fddba3695`, última revisión 2026-09-21), copiada a `data/raw/`. `reviewed = true` solo donde coinciden dos fuentes; el resto sigue en `false`. Nadie ha revisado a mano. `exit_events.csv` y `price_jump_review.csv` siguen vacíos.

**Antes de rellenar**: estimar las horas (137 revisiones de BME, cambios de código indistinguibles de salidas). Es trabajo manual aún no presupuestado.

`index_membership/` tiene un CSV por índice. Las tablas derivadas (`universe_membership`, calendarios Parquet) no viven aquí: se generan y quedan fuera de git.
