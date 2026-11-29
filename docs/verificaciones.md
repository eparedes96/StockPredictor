# Verificaciones técnicas pendientes
Una "semana de verificaciones" al inicio del desarrollo. Cada una acaba como **resuelta** o **descartada**, con la evidencia. Hoy ninguna está hecha.

| # | Verificación | Dónde se necesita | Estado |
|---|---|---|---|
| 1 | pandera.polars, calendarios y polars con `uv.lock` en Python 3.12 (las pruebas previas fueron con 3.13 y polars 2.2.0); pandera con tablas grandes, `Decimal` y `LazyFrame` | ADR 0003, contratos de P2 | **parcial (CV-1)**: pandera 0.36.0 y polars 2.2.0 con `uv.lock`, Python 3.12 y 3.11 (CI), sobre 589.886 filas reales: validación en 0,12 s; checks por fila con `LazyFrame` y unicidad por varias columnas funcionan. Sin probar: `Decimal` y calendarios |
| 2 | `join_asof` de polars con el caso real (P3 43a) | `transform/align` | pendiente |
| 3 | Varianza con solape; submuestras no solapadas, HAC con corrección de Harvey, Leybourne y Newbold (1997), bootstrap por bloques | ADR 0022 | pendiente |
| 4 | PSI frente a KS y sus umbrales | `monitoring/` | pendiente |
| 5 | Compatibilidad de polars con LightGBM y scikit-learn | `training/` | pendiente |
| 6 | Límite `start` de los calendarios | `tools/calendars/` | pendiente |
| 7 | Prueba de scrip con 2 o 3 empresas y test de regresión de `adj_close` entre instantáneas de Yahoo | P2 | **parcial (CV-1)**, ver abajo |
| 8 | Regla del `Close` real de España con las empresas reales del universo y una agrupación conocida | ADR 0013 | pendiente |
| 9 | Acciones en circulación en España (BORME) en 3 a 5 empresas | P4 valoración | pendiente |
| 10 | Taxonomía de CNMV: impuesto sobre beneficios y beneficio antes de impuestos; tasas legales | ROIC | pendiente |
| 11 | Hora oficial de publicación del FX del BCE | P8 | pendiente |
| 12 | ITF: tasas y fechas con fuente oficial | ADR 0028, 0047 | parcial: 0,2 %, > 1.000 M€ al 1-12 anterior y entrada en vigor 2021-01-16 confirmados en fuentes secundarias (2026-11-29); texto del BOE y lista de la AEAT sin leer (el proxy los bloquea); alcance sobre cortos y recompras sin verificar |
| 13 | Cobertura de Bolsamanía fuera del IBEX y composición histórica del Mercado Continuo | ADR 0027 | pendiente |
| 14 | Serie del IBEX 35 con dividendos: descarga gratuita | P6 benchmark | pendiente |


## Resultados de CV-1 (2026-11-29)
**Verificación 1 (pandera.polars).** Instalado con `uv add "pandera[polars]"` (0.36.0). Los contratos de `prices_daily` y `price_adjustment_events` (`quality/schemas.py`) validan 589.886 filas reales en 0,12 s. Los tests corren en Python 3.11 y 3.12 (CI). No se probaron `Decimal` ni calendarios.

**Verificación 7a (regresión de retornos entre instantáneas).** Existen dos instantáneas de Yahoo (`2026-11-26` y `probe2`), pero ambas son del **mismo día** (probe2, 2026-11-26 15:47 UTC): 276.452 retornos comparados en 49 empresas, 0 distintos a 1e-5, máximo 1,8e-6 (ruido de redondeo). Eso prueba que la descarga es estable en el mismo día, **no** que los retornos sobrevivan a un dividendo posterior (el reescalado retroactivo). Esa prueba exige otra descarga completa tras un ex-dividendo (por ejemplo, una semana después); `compare_snapshot_returns` ya está implementada y probada con fixtures (niveles reescalados, retornos iguales).

**Verificación 7b (scrip y dividendos flexibles, Santander, Iberdrola, Repsol; Yahoo frente a Bolsamanía 2006-12 a 2014-12).** Los escalones de `adj_close/close` de Yahoo se explican por dividendos declarados: 96 de 96 en Santander, 53 en Iberdrola (59 dividendos declarados) y 56 de 56 en Repsol, más los splits declarados (2, 1 y 0). Contra el cierre real de Bolsamanía, el cociente `close_raw / close_split_adjusted` tiene saltos persistentes (más de 3 sesiones) sin evento declarado a ±3 días: 11 en Santander, 7 en Iberdrola (más el split 4:1 del 2007-10-08, que sí está declarado) y 9 en Repsol. Varias fechas coinciden entre las tres (2006-12-05, 2010-09-02, 2011-08-10, 2011-08-17, 2011-09-08), lo que apunta a desfases entre fuentes y no a eventos de cada empresa, pero **la causa no está verificada**. No se confirmó ningún tratamiento de scrip: Yahoo registra en Santander un `split` el mismo día que un dividendo (2011-01-17) y no se pudo contrastar con una fuente oficial. Consecuencia: el retorno de Yahoo puede diferir del retorno total real en esas fechas; se declara en `docs/limitaciones.md`.
