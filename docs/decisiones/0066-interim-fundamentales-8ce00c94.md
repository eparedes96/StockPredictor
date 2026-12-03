# ADR 0066: Interim vigente de fundamentales 8ce00c94 (2026-12-03)
**Estado.** Aceptado por Enrique (tarjeta del hilo "Conseguir fundamentales del IBEX 35", 2026-12-03).

**Contexto.** Al extraer el raw de la CNMV (instantánea 2026-11-30) en el PC de Enrique y reconstruir con `build-interim-fundamentals`, el hash salió 8ce00c9478490989 y no e355915005744793, que citan ADR 0056 y los informes fs2-fs5. Los sha256 de los 10.897 ficheros coinciden con `sha256_all.txt`.

**Medido (comparando el `quality_report` de e3559… con el nuevo).**
- Documentos leídos de emisores mapeados: 2.021 → 2.060; informes: 1.748 → 1.775 (+27).
- Los +27 son solo de taxonomías antiguas de empresas generales: `ipp-gen-2008` 610 → 634 y `ipp_ge_2016` 209 → 212. `ipp_ge_2019`, bancos y aseguradoras no cambian.
- Los deltas por concepto (+54 en equity, total_assets y total_liabilities_equity) cuadran con +27 informes en dos ámbitos; identidad contable 0 fallos de 3.539; reexpresiones 568 → 574.
- Todos los informes nuevos están en `manifest.csv`.

**No comprobado.** Qué 27 informes son exactamente y si cambian valores o `available_at` de los 1.748 comunes: el interim antiguo no existe en el PC. Además, `xbrl/` tiene 2.316 ficheros sin registro en `manifest.csv` ni `documents.csv`; el interim no los usa y deben separarse o documentarse.

**Decisión.** El interim vigente de fundamentales pasa a ser **8ce00c9478490989**. e355915005744793 queda como histórico: las cifras de ADR 0056-0059 y de los informes fs2-fs5 corresponden a él y no se reescriben. Todo reentrenamiento con fundamentales usa el nuevo hash y lo anota.

**Alternativas.** Recuperar el raw original (descartado: no existe copia); mantener e3559… (no reproducible).

**Consecuencias.** Los resultados de la ablación FS-5 deben repetirse con el nuevo hash antes de citarlos como vigentes; cuenta como nueva ejecución a efectos de ADR 0020. Pendiente: documentar los 2.316 ficheros sin manifiesto.
