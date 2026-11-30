# Catálogo de features (CV-3, ADR 0041)
Fuente de verdad de las definiciones: `configs/features.yaml` (`technical`); código en `src/stockpredictor/features/technical.py`. Entrada: `adj_close` hasta el cierre de `t`; ventanas en sesiones del calendario de la cotización; un hueco de precio no se rellena.

| Feature | Fórmula | Ventana | Mín. obs. | Nulo si |
|---|---|---|---|---|
| `ret_21d` | `ln(P_t / P_{t-21})` | 21 | 2 puntos | falta P_t o P_{t-21} |
| `ret_63d` | `ln(P_t / P_{t-63})` | 63 | 2 puntos | ídem |
| `ret_126d` | `ln(P_t / P_{t-126})` | 126 | 2 puntos | ídem |
| `momentum_12_1` | `ln(P_{t-21} / P_{t-252})` | 252 | 2 puntos | ídem |
| `vol_20` | desv. típica muestral de retornos log diarios | 20 | 16 | < 16 retornos válidos |
| `vol_60` | ídem | 60 | 48 | < 48 |
| `dist_ma_50` | `P_t / media(P, 50 sesiones) - 1` | 50 | 40 | sin P_t o < 40 precios |
| `dist_ma_200` | ídem | 200 | 160 | sin P_t o < 160 |

**Baselines transversales** (`features/baselines.py`): `momentum_12_1`, `reversal_1m = -ret_21d`, `low_vol_60 = -vol_60`. Mayor = mayor retorno esperado.

**Normalización** (`transform/normalize.py`): por defecto rango transversal por fecha en [-0,5, 0,5], sin estado. Ablación: `RobustZ` (winsorizing [1, 99] + z robusta, `fit` solo con train).

**Nulos.** Filas `split_only` y `close_only` (sin `adj_close`): las ocho técnicas son nulas por diseño. Imputación para modelos lineales: mediana del train de cada fold (CV-8); LightGBM acepta NaN. Cobertura real: `docs/informes/cv3/cobertura.md`.

**Fuera de esta fase:** beta 252, RSI, MACD, volumen.
**Colinealidad:** las ocho están muy correlacionadas; la tabla de correlaciones se entrega en CV-11.

## Fundamentales (FS-4, ADR 0057)
Código `src/stockpredictor/features/fundamentals.py`; entrada = salida de `transform.fundamentals.align_fundamentals`; lista firmada en `configs/preregistered.yaml` (`phase2_signal.fundamentals`). Denominador ≤ 0 → nulo + estado `denominator_non_positive`. Financieras: solo las marcadas "F".

| Feature | Fórmula | F |
|---|---|---|
| `roe_ttm` | `RN_ttm / media(patrimonio t0, t6, t12)` | sí |
| `roa_ttm` | `RN_ttm / media(activos t0, t6, t12)` | no |
| `net_margin_ttm` | `RN_ttm / ingresos_ttm` | no |
| `debt_to_assets` | `deuda financiera t0 / activos t0` | no |
| `revenue_growth_yoy` | `ingresos_ttm / ingresos_ttm_hace_1_año - 1` | no |
| `net_income_growth_yoy` | `(RN_ttm - RN_ttm_1a) / abs(RN_ttm_1a)` | sí |
| `accruals_to_assets` | `(RN_ttm - FCO_ttm) / media(activos)` | no |
| `days_since_report` | días naturales desde `available_at` del último informe | sí |

Apagadas: P/E, P/B, P/S, dividend yield. Cobertura y colinealidad: `docs/informes/fs4/features_report.md`.
