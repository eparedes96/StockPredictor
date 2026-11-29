# ADR 0038: Pre-registro de las cantidades del corte vertical (2026-11-29)
**Estado.** Aceptado por el coordinador por delegación de Enrique (modo automático, 2026-11-29); pendiente de revisión de Enrique. Firma `configs/preregistered.yaml` (ADR 0020). Implementa CV-0 del plan del corte vertical.

**Contexto.** El corte vertical (IBEX 35, solo precios, h90 con réplica a h365; ADR 0037) es universo de validación técnica: el MDE medido es 0,116 a h90 y 0,258 a h365, así que ningún RankIC se usa para elegir modelos. Aun así, las cantidades que hoy eran `null` o provisionales deben fijarse **antes de ver ninguna métrica de modelo**, porque CV-8 las usa y cualquier cambio posterior cuenta como hash nuevo (ADR 0020). Este ADR se fusiona antes de la primera ejecución de CV-8. No se ha mirado ninguna métrica de modelo para elegirlas; las únicas cifras usadas son las de P1-0 (`docs/informes/p1_0`), que no dependen de ningún modelo.

**Decisión.** Valores en `configs/preregistered.yaml` (`status: signed`):

| Cantidad | Valor | Razón |
|---|---|---|
| `min_train_years` | 8 | Cifra titular de P1-0 (N_eff 62 a h90, 13 a h365). Sensibilidad medida: 5 años da MDE 0,104 / 0,222, 10 años da 0,125 / 0,286 (h90 / h365). Más train baja N_eff; menos train da un modelo con menos historia. Se elige 8 por ser el término medio y no se retoca. |
| `min_test_years` | 1 | Cada fold evalúa un año de fechas de decisión (≈52 semanales o 12 mensuales). |
| `step_months` | 12 | Ventana expansiva con reajuste anual: pocos folds (≈15 con reserva de 3 años) y coste bajo. Un paso menor aumenta el solape de etiquetas sin aportar observaciones independientes. |
| Métrica primaria | RankIC medio por submuestras no solapadas, todos los desfases, sobre `y_cs`; h90 es el horizonte principal y h365 réplica | ADR 0022. Secundarias: RankIC con todas las fechas, bootstrap por bloques y permutación. |
| Candidatos cerrados | `ridge_rank_8f` (Ridge, 8 técnicas, rango transversal, mediana imputada solo con train, alfa por `inner_splits`) | Rejilla fija de alfa: 0,01; 0,1; 1; 10; 100; 1.000; 10.000. LightGBM entra solo como prueba de interfaz (CV-9, hiperparámetros fijos, sin tuning) y no es candidato. |
| Features | `ret_21d`, `ret_63d`, `ret_126d`, `momentum_12_1`, `vol_20`, `vol_60`, `dist_ma_50`, `dist_ma_200` | Las ocho de CV-3. Ninguna añadida después. |
| Presupuesto de trials | 6 hashes de configuración por horizonte | Cuentan candidato, ablaciones (`robust_z`, `no_close_only`), LightGBM y cualquier reejecución con config distinta. Se usa para deflactar (ADR 0021); superarlo exige ADR nuevo. |
| Comparaciones confirmatorias | Ridge frente a momentum 12-1, reversión 1m y baja volatilidad 60, diferencia de RankIC por submuestras, por horizonte | Seis contrastes en total, sin corrección entre ellos (ADR 0022). Todo lo demás es exploratorio. |
| Costes | 10 / 25 / 50 pb por lado (baja / media / alta), marcados **"supuesto"**; regímenes `epoch` (ITF desde 2021-01-16) y `today` (ITF en todo el histórico); ITF 0,2 % en todas las compras españolas | Los pb son un supuesto sin dato de bróker. Aplicar el ITF a todas las compras es una cota conservadora porque no hay fuente de acciones en circulación para España. Tasas y fechas del ITF **sin verificar** con la AEAT (CV-10 debe cerrarlo). Dividendos brutos. |
| Liquidez | Valor negociado medio de 20 sesiones ≥ 1.000.000 EUR (supuesto); `close_only` sin volumen marcado "no filtrable" | No se calibró con datos; si excluye una parte grande de las fechas, CV-10 lo informa pero no cambia el umbral. |
| Test final | Mecanismo construido y probado; **no se abre** en el corte vertical | Con MDE no concluyente, la única consulta del bloque reservado se gastaría sin ganar nada. Se reabre la decisión tras el go/no-go 2. |

Quedan en `null` solo las cantidades de fundamentales (`max_staleness_days`, `quality_acceptance_thresholds`) y los presupuestos de horas, que fija Enrique y no bloquean. `stockpredictor.evaluation.preregistration.load_signed` falla si el archivo no está firmado o si falta cualquier cantidad que usan CV-5 a CV-10; CV-8 debe llamarlo antes de entrenar.

**Alternativas.**
- *min_train_years 5 o 10.* 5 da más ventanas pero un modelo con poca historia; 10 reduce N_eff a h365 a 12. Sin evidencia para preferirlos; se mantiene la cifra titular de P1-0.
- *Paso trimestral o mensual.* Más folds, mismas observaciones independientes y más coste.
- *LightGBM como segundo candidato con tuning.* Con N_eff 62 y ocho features colineales gasta presupuesto de trials sin poder detectar nada; descartada.
- *Corregir las seis comparaciones confirmatorias (Holm).* Es más estricto pero el resultado ya es no concluyente por diseño; se mantiene el ADR 0022 y se declara.

**Consecuencias.**
- Cambiar cualquier valor después de CV-8 es un hash nuevo y exige ADR nuevo con fecha.
- Los costes y la liquidez no pueden presentarse como definitivos: están etiquetados "supuesto".
- Lo no verificado: tasas y fechas del ITF, nivel de los costes por lado, umbral de liquidez, y que 8 años y paso anual sean óptimos (no se pretende que lo sean, solo que estén fijados de antemano).
