# ADR 0051: Pre-registro de la fase de señal (FS-0) (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. Firma el bloque `phase2_signal` de `configs/preregistered.yaml` (ADR 0020, mismo método que el ADR 0038). Se fusiona **antes** de cualquier extracción de fundamentales y de cualquier ejecución de FS-5. No se ha mirado ninguna métrica de modelo de la fase para elegir estas cantidades; las únicas cifras usadas son las de P1-0 y del corte vertical, que ya eran públicas en el repositorio.

**Contexto.** Los ADR 0049 y 0050 abren la fase de señal. Las cantidades de fundamentales (`max_staleness_days`, retraso conservador) estaban en `null` o "fuera del corte vertical". La regla 7 exige fijarlas antes de ver métricas y `load_phase2` (nuevo) falla si falta alguna.

**Decisión (valores en `configs/preregistered.yaml`, `phase2_signal`).**

| Cantidad | Valor | Razón |
|---|---|---|
| Referencia | `low_vol_60` (primaria); `ridge_rank_8f` (secundaria) | Es lo único que explicó la cartera del Ridge (corr. de rangos 0,81). |
| Candidatos | `ridge_price` (ya hecho, sin trial nuevo), `ridge_fund`, `ridge_price_fund`; Ridge, rango transversal, mediana solo con train, rejilla de alfa del ADR 0038 | LightGBM no es candidato: con N_eff 62 y 13 no hay potencia para distinguir modelos. |
| Features de fundamentales (8) | `roe_ttm`, `roa_ttm`, `net_margin_ttm`, `debt_to_assets`, `revenue_growth_yoy`, `net_income_growth_yoy`, `accruals_to_assets`, `days_since_report` | Ratios que no necesitan precio. Escaladas por activos o ventas; denominador ≤ 0 → NaN + indicador. Ninguna se añade tras ver una métrica (margen operativo queda fuera). |
| Entidades financieras | Conjunto propio (`roe_ttm`, `net_income_growth_yoy`, `days_since_report`); el resto "no aplica"; lista en `data/reference/financial_entities.csv`, que se crea en FS-2 antes de calcular ninguna métrica | Bancos y aseguradoras no tienen deuda ni margen comparables. |
| Valoración (P/E, P/B, P/S, dividend yield) | Apagada | Regla 4 y ADR 0013: faltan 10 cierres reales verificados (V3) y acciones en circulación con fecha (V4). |
| Sector histórico como feature | Prohibido | Solo existe el sector actual: look-ahead leve. |
| Retraso conservador | `max(122 días, percentil 95 de los retrasos observados antes del bloque reservado)` | 122 días ≈ 4 meses es un **supuesto**: el plazo de 3 meses del primer semestre (ampliado de 2 a 3 por la Ley 11/2015) aparece en fuentes, el de 4 meses del anual **no está verificado**. El máximo evita que el supuesto sea optimista. |
| `max_staleness_days` | 400 | Un ciclo anual (365) más 35 días de margen; pasado eso falta un informe y la feature es NaN. **No calibrado con datos**; se mide la cobertura resultante en FS-3 y se informa, sin cambiarlo. |
| TTM semestral | Solo donde existan los tres periodos (anual previo + semestre actual − mismo semestre previo) | Si no, NaN + indicador. |
| Presupuesto de hashes | Techo 10 por horizonte confirmatorio, acumulado (ADR 0050) | h90: 4 + 3 + 3; h365: 2 + 3 + 3. |
| Familia confirmatoria | `ridge_price_fund` frente a `low_vol_60` en h90 y en h365: **2 contrastes**, corrección **Holm**, α familiar 0,05 | Con 2 contrastes, Holm es válido con dependencia arbitraria y menos conservador que Bonferroni. El p-valor sale de bootstrap por bloques (≥ N días) de la diferencia de RankIC; el contraste por submuestras no solapadas (ADR 0022) sigue siendo el principal. |
| Contrastes secundarios | `ridge_price_fund` frente a `ridge_price`; `ridge_fund` frente a `low_vol_60` | Se informan sin afirmación de superioridad. |
| Deflación por hashes | Columna adicional "robusto" = Bonferroni por el total de hashes del horizonte; **no** es la condición de éxito | Exigirla (alfa 0,005 con 10 hashes) haría imposible el éxito con MDE 0,114 y no distinguiría nada; se informa para que el lector la vea. |
| Éxito de FS-5 | Holm rechaza en la familia **y** diferencia de RankIC > 0 **y** diferencia neta de costes > 0 (conjunto común de filas, escenario `mid`, régimen `today`, el más conservador) | Etiqueta si se cumple: "consistente, no confirmado". Si no: "los fundamentales no aportan sobre baja volatilidad 60" y se sigue a MH-4 y CO-2 solo con precio. El test final no se abre. |
| Paradas | (a) FS-1: 2 intentos de extractor con cobertura IBEX < 4 años con `available_at` real en más de un tercio de miembros; (b) presupuesto agotado; (c) h30 no viable en neto: se archiva sin entrenar | Plan, sección 7. |
| Congelado tras la primera métrica | `y_cs`, rejilla de alfa, features, candidatos, referencia, criterio | Un cambio es hash nuevo y ADR nuevo. |

**Alternativas.**
- *Holm sobre los 4 contrastes (con los secundarios).* Resta potencia al que importa; los secundarios no sostienen ninguna afirmación.
- *Bonferroni por hashes como condición.* Ver tabla: éxito imposible por construcción.
- *`max_staleness_days` = 200 (un semestre y margen).* Convertiría en NaN cualquier informe que se retrase o falte uno, y exige calibrar con datos que aún no existen; 400 es menos informativo pero no descarta información válida.
- *Incluir margen operativo y valoración aproximada.* Valoración aproximada con acciones de la portada es de calidad baja; queda como ablación exploratoria que gasta el hash de reserva de FS-5, no en la lista cerrada.

**Consecuencias.**
- 16 features en `ridge_price_fund` frente a N_eff ≈ 13 a h365: el Ridge con rango y rejilla fija lo tolera mejor que un árbol, pero el informe debe declarar los factores efectivos (VIF y colinealidad medidos antes de entrenar, FS-4) y no leer diferencias de 0,03 a 0,05 como evidencia.
- `stockpredictor.evaluation.preregistration.load_phase2` falla si falta o es null cualquier cantidad, o si gastado + planificado supera el techo; FS-5 y MH-4 deben llamarlo antes de ejecutar.
- Lo no verificado: el plazo legal del informe anual, que 400 días sea un buen tope, que Holm y bootstrap por bloques con N_eff ≈ 13 a h365 tengan el tamaño nominal (el MDE a h365 es 0,256), y que MH-4 pueda implementar la permutación compartida (V5).
