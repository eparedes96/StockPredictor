# ADR 0059: Ablación pre-registrada de FS-5 (precio, fundamentales y ambos) (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. Ejecuta lo firmado en los ADR 0050 y 0051; no cambia ninguna cantidad pre-registrada. **No abre el test final.**

**Contexto.** FS-3 a FS-5 dejaron alineación, features y normalización de fundamentales. Faltaba ejecutar la ablación pre-registrada y fijar cómo se ensambla el dataset ampliado.

**Decisión.**
- `build-dataset --fundamentals-dir` escribe `fundamentals.parquet` junto al dataset (claves, ocho features, rangos y estados) y lo anota en el manifiesto con sha256 y el hash del interim de fundamentales. **No cambia `dataset_hash`**: con el interim de precios `143fa5ab0f3395d1` salen `61305fd410c7e3df` (h90) y `b842b94c5f9e0391` (h365), los mismos que el ADR 0050.
- `ablation-fundamentals` (`training/fs5.py`, `evaluation/fs5_report.py`) corre `ridge_price`, `ridge_fund` y `ridge_price_fund` sobre las mismas filas, folds y rejilla de alfa, en h90 y h365, y compone la familia confirmatoria (`ridge_price_fund` frente a `low_vol_60`, 2 contrastes) con Holm sobre el p del bootstrap por bloques. Las diferencias de cartera neta usan el conjunto común de filas, el escenario `mid` y el régimen `today`.
- **Presupuesto de hashes.** Los tres candidatos son hashes nuevos por horizonte, **incluido `ridge_price`**: los runs de CV-8 usaron el interim `868314d21ccc5158` (dataset `7b01f60e…` / `3430092…`), no disponible aquí, y el hash incluye `dataset_hash` y la versión de código. Se gasta así la reserva de FS-5 (`planned.fs5 = 3`). Tras el run: h90 7 de 10, h365 5 de 10. Quedan 3 por horizonte para CO-2 (h90: 7 + 3 = 10, sin margen; h365: 5 + 3 = 8).
- El p-valor de Holm sale del bootstrap por bloques (ADR 0051); el p principal por submuestras no solapadas se informa al lado.

**Resultado (con sesgo de supervivencia; ver `docs/informes/fs5/informe.md`).** Veredicto pre-registrado: **los fundamentales no aportan sobre baja volatilidad 60**. `ridge_price_fund` frente a `low_vol_60`: diferencia de RankIC 0,007 (h90) y 0,000 (h365); p de Holm 1,0 en ambos; diferencia neta de la cartera larga −0,8 % (h90) y −1,2 % (h365) anuales (IC que incluyen 0). `ridge_fund` solo: RankIC −0,026 (h90) y −0,066 (h365). La cartera de `ridge_price_fund` se explica en un R² de 0,79 (h90) y 0,71 (h365) por el exceso de baja volatilidad.

**Alternativas.** Mantener `ridge_price` del CV-8 como candidato ya gastado: no es comparable fila a fila porque el dataset es otro. Reescribir `dataset_hash` para incluir fundamentales: rompe la reproducción del corte vertical. Recortar la ablación a un solo horizonte: la familia declarada tiene dos.

**Consecuencias.**
- **Imputación (riesgo declarado en el ADR 0058, medido).** En el test, la fracción de rangos nulos imputados en las cinco ratios no comunes va de 26,5 % (mínimo por fold, financieras `not_applicable`) a más del 90 % en los folds de 2008-2009, cuando casi no hay informes; en el train de los dos primeros folds, 100 % en `roe_ttm`. En esos folds los fundamentales son constantes y su coeficiente es cero: el candidato `ridge_price_fund` se comporta como `ridge_price`. Medias por fold y columna en el informe y en `imputation_share.csv` de cada run.
- `ridge_fund` se evalúa en 749 de 801 fechas (52 sin RankIC definido; coincide con el tamaño del primer bloque de test, que casi no tiene informes, pero no se ha comprobado la causa).
- N_eff por fold: 4 a 5 (h90) y 1 a 2 (h365); el MDE del RankIC de cada señal sigue por encima del efecto de interés (no concluyente por diseño). El MDE de la **diferencia** emparejada es menor (0,048 y 0,126), pero el resultado sigue sin sostener afirmación alguna.
- Camino: según el plan, MH-4 y CO-2 continúan **solo con precio** (los fundamentales no se archivan como candidato hacia delante). Lo que no se ha comprobado: que la ausencia de aportación se deba a los datos y no a la cobertura de 2008-2015; no se reajusta nada para comprobarlo (sería un hash nuevo y un ADR).
- Tests: `tests/unit/test_fs5.py` (Holm, deflación, veredicto, ida y vuelta de la tabla).
