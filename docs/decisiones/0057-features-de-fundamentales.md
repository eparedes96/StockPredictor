# ADR 0057: Features de fundamentales (FS-4) (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. No cambia ninguna cantidad firmada en el ADR 0051.

**Contexto.** FS-3 (ADR 0056) entrega TTM, TTM de hace un año y saldos `t0/t6/t12` alineados por `available_at`. El ADR 0051 fijó la lista cerrada de ocho features. Falta calcularlas sin añadir lógica as-of a `features/`.

**Decisión** (`src/stockpredictor/features/fundamentals.py`, `fundamental_features`).
- **Lista cerrada, sin añadidos:** `roe_ttm`, `roa_ttm`, `net_margin_ttm`, `debt_to_assets`, `revenue_growth_yoy`, `net_income_growth_yoy`, `accruals_to_assets`, `days_since_report`. `load_spec` falla si código y `preregistered.yaml` difieren.
- **Medias de balance (ADR 0004):** media de los saldos disponibles entre `t0`, `t6` y `t12` (3, 2 o 1); se exige `t0`; `avg_n_equity` y `avg_n_assets` registran el caso. `debt_to_assets` usa el saldo `t0` (no media), como fija la fórmula firmada.
- **Crecimiento de resultado** con `|base|` en el denominador (fórmula firmada): con base negativa, pasar de −8 a −4 da +0,5. Base 0 → nulo más estado.
- **Nulos:** denominador ≤ 0 → nulo más estado `denominator_non_positive`, nunca `inf`. Cada feature lleva `<f>_status` con los estados de FS-3 más `no_report`, `stale` y `denominator_non_positive`. Prioridad: `not_applicable` (entidad financiera), `no_report`, `stale`, estado de las entradas, valor ausente (`not_reported`), denominador.
- **Entidades financieras** (`financial_entities.csv`, 10): solo `roe_ttm`, `net_income_growth_yoy` y `days_since_report`; el resto `not_applicable`, sin leer las cifras. `is_financial` explícita (ADR 0025).
- **`days_since_report`** se entrega siempre que hay informe, también si está obsoleto (es el dato que se informa).
- **Apagado:** P/E, P/B, P/S, dividend yield (regla 4, ADR 0013; sin acciones en circulación). Sector histórico no es feature.
- **Sin normalización aquí:** el rango transversal por fecha se aplica en el dataset (FS-5), como en las técnicas. La imputación de Ridge (mediana del train) también es de FS-5.
- **Informe** (`stockpredictor report-fundamentals-features`, `docs/informes/fs4/features_report.md`): cobertura por año y fecha, estados, correlación, VIF y factores efectivos (k90 y razón de participación), de las ocho y del conjunto de dieciséis. Sin métricas de modelo ni de target.

**Alternativas.** Media de dos balances (más simple, menos robusta, ADR 0004); `debt_to_assets` con media (se aparta de la fórmula firmada); rellenar financieras con features propias adicionales (no firmadas); imputar en `features/` (estado fuera de `fit`).

**Consecuencias.**
- Tests en `tests/unit/test_features_fundamentals.py` y `tests/leakage/test_fundamentals_features_leakage.py` (alineación más ratios de punta a punta: una publicación posterior no altera filas pasadas; el módulo no contiene uniones por fecha).
- Cobertura (IBEX, con sesgo de supervivencia): entre no financieras, las ocho existen en ~85-90 % de las filas desde 2019 y 67-76 % en 2010-2016 (el crecimiento exige otro año de historia). 2008-2009 casi sin features con TTM.
- Colinealidad medida: las ocho de fundamentales ≈ 6 factores para el 90 % de la varianza (razón de participación 5,15; mayor VIF 6,3 en `roa_ttm`, con `roe_ttm`/`net_margin_ttm` correlacionadas 0,8/0,73); el conjunto de dieciséis ≈ 9 (VIF máximo 12,3 en `dist_ma_200`, ya presente en el conjunto de precio). No cambia el diseño (sin umbral firmado).
