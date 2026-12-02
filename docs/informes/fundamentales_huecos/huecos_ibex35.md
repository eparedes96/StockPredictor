# Huecos de fundamentales del IBEX 35 (2026-12-02)

Base: interim `e355915005744793` (40.644 filas) frente a `data/reference/index_membership/ibex35.csv` (119 empresas, 158 intervalos). Cifras medidas en esta sesión con DuckDB; lo no comprobado va marcado.

## Huecos medidos
| # | Hueco | Medida | Vía propuesta | Prio |
|---|---|---|---|---|
| H1 | Pre-2008: ningún fundamental | 59 de las 84 salidas salieron antes de 2008 y 0 de ellas tienen cifras; los miembros vivos en 2000-2007 solo tienen cifras desde 2008-06 | El IPP devuelve 400 antes de 2008-S1 (ADR 0054). Alternativas: 20-F de la SEC (Telefónica, Santander, BBVA; sin XBRL antes de ~2009), informes anuales en PDF de la CNMV. **No verificado** que se pueda automatizar | A (sesgo de supervivencia) |
| H2 | Naturgy e IAG ausentes | No están en la lista de emisores del IPP (437); 0 filas | CNMV "Información financiera" por NIF (mi GET desde el cloud da 403; hay que probar desde el navegador de Enrique); ESEF anual 2021+ en filings.xbrl.org (IAG 2021-2025, Naturgy 2023-2025, comprobado) | A |
| H3 | ArcelorMittal | IPP sin periodos XBRL; 0 filas | SEC `companyfacts` CIK 1243429: IFRS, 338 conceptos, formularios 20-F y 6-K, fechas `filed`; Equity desde 2014, Assets desde 2016 (comprobado). Cifras en USD | A |
| H4 | Sin trimestres | El IPP solo trae semestres (V1) | Sin vía gratuita automatizable verificada. SEC 6-K solo cubre ArcelorMittal | B |
| H5 | Solo 11 conceptos | Faltan EBIT, EPS, acciones, activo/pasivo corriente, intereses, capex, dividendos | El XBRL del IPP contiene el estado completo (códigos I1xxx); extender `taxonomy_concept_map.csv` y reconstruir el interim. Necesita el raw, que en el PC sigue comprimido | A (barato) |
| H6 | Cola de empresas | Ferrovial termina en 2022-12 (pasó a Países Bajos); Cintra sin datos (salió 2009-12) | Ferrovial: ESEF/SEC desde su nueva sede (no verificado) | B |
| H7 | Versión original | El IPP puede traer ya la cifra reexpresada (V2) | Sin vía gratuita; queda como limitación | B |
| H8 | Acciones en circulación | Sin fuente verificada para España | Fuera de este hilo si lo cubre otro | — |

## Qué no se pudo comprobar hoy
- `device_bash` del PC no arranca (virtualización apagada), así que no puedo extraer los 480 tar del raw. Hace falta una sesión de Remote Control en el PC.
- Precios de EODHD/FMP: las páginas oficiales no se leen desde el cloud; ver `planes/datos_entrada/apis_ibex35_notas_fundamentales.md`.
