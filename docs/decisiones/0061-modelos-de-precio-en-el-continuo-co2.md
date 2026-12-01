# ADR 0061: Modelos de precio en el Mercado Continuo líquido (CO-2, 2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. Ejecuta CO-2 del plan de la fase de señal con las cantidades ya firmadas (ADR 0050, 0051, 0053 y 0060); no cambia ninguna.

**Contexto.** FS-5 (ADR 0059) concluyó que los fundamentales no aportan sobre baja volatilidad 60 y MH-4 (ADR 0060) dejó 3 hashes por horizonte confirmatorio a CO-2 (h90 7/10, h365 5/10). El Continuo no tiene composición histórica gratuita (CO-0), así que su universo es la regla de liquidez del ADR 0053 (mediana de 60 sesiones de precio × volumen ≥ 1 M€), con sesgo de supervivencia mayor que el del IBEX.

**Decisión.**
- **Solo precio** (FS-6): `ridge_price` y las tres baselines transversales sobre las mismas filas de test, en {30, 90, 182, 365}. No se repiten `ridge_fund` ni `ridge_price_fund`: los fundamentos de CNMV de los 437 emisores existen, pero la ablación del IBEX los descartó y no hay hash que sobre en h90.
- **Universo.** `--universe continuo` en `build-dataset`: `eligible.parquet` (sha256 `2385a728c5556e53…`, el del ADR 0053) se convierte en intervalos de sesiones consecutivas elegibles (`universe/continuo.eligibility_intervals`), de modo que el esqueleto del panel, el target `y_cs` (mediana por fecha **del universo líquido**) y los folds son los de siempre. El hash del dataset cambia con el universo. Interim `2a98502b6371a618`; datasets h30 `9869efde480d1cdd`, h90 `f461d7efe0608971`, h182 `913c25d5dcf6e76a`, h365 `80a3e5de3de4e13b`.
- **Presupuesto acumulado entre universos.** Un `ridge_price` en el Continuo es un hash nuevo (ADR 0050). `training/co2.budget_check` cuenta los hashes de cada horizonte en **todos** los universos del libro (el ledger por universo no bastaba) y falla si se pasa el techo o los reservados a CO-2. Gastado: **1 hash nuevo por horizonte**. Tras CO-2: **h30 2/4, h90 8/10, h182 2/4, h365 6/10**. Quedan 2 por horizonte confirmatorio y 2 por exploratorio.
- **Comando.** `stockpredictor report-continuo-curve` (mismo máx-t, Holm, costes de MH-3 y cartera que MH-4; `evaluation/horizon_curve.run` parametrizado por etiqueta, paso y sesgo). Informe en `docs/informes/co2/`.
- **Etiqueta.** Todo resultado lleva "sesgo de supervivencia reforzado" y "costes = supuesto". El test final sigue cerrado.

**Resultado (descriptivo; no hay hallazgo).** Ninguna celda tiene `p` máx-t < 0,05 y todas las de `ridge_price` son "no concluyente" (RankIC 0,034 / 0,048 / 0,064 / 0,073 a h30 / h90 / h182 / h365; MDE 0,066 / 0,113 / 0,175 / 0,252; N_eff 163 / 62 / 30 / 13). `ridge_price` no se separa de baja volatilidad 60 (0,030 / 0,045 / 0,062 / 0,089). Los RankIC del Continuo son algo mayores que los del IBEX y los MDE algo menores, pero el 68,6 % de las filas de test son miembros del IBEX (≈ 42 empresas por fecha, de las que ≈ 13 no son IBEX): es un IBEX con unas pocas empresas más, no un universo distinto. Es consistencia, no confirmación: mismos años, mismo ciclo, mismos precios.

**Alternativas.** Gastar más hashes (repetir con fundamentales o con LightGBM): h90 queda en 8/10 y nada lo pide. Repetir con el universo `continuo` sin filtro de liquidez (Bolsamanía sin volumen y sin deslistadas: peor sesgo y no comparable). Contar el hash solo dentro del universo (subestima el garden of forking paths, ADR 0050).

**Consecuencias.**
- El MDE con el universo líquido sigue lejos de 0,05; el Continuo no abre una vía para afirmar poder predictivo (el "0,081 / 0,188" de ADR 0036 era sin filtro de liquidez).
- Sin verificar: ajuste por splits del volumen de Yahoo, reutilización de tickers en las series del Continuo, y reproducción en el PC con Windows (V6).
- La regla de liquidez es nominal: el universo de 2000 tiene 16 valores y el de 2018, 57; el panel de test de h90 va de 29 a 55 empresas por fecha.
