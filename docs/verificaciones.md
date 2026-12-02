# Verificaciones técnicas pendientes
Una "semana de verificaciones" al inicio del desarrollo. Cada una acaba como **resuelta** o **descartada**, con la evidencia. Hoy ninguna está hecha.

| # | Verificación | Dónde se necesita | Estado |
|---|---|---|---|
| 1 | pandera.polars, calendarios y polars con `uv.lock` en Python 3.12 (las pruebas previas fueron con 3.13 y polars 2.2.0); pandera con tablas grandes, `Decimal` y `LazyFrame` | ADR 0003, contratos de P2 | **parcial (CV-1)**: pandera 0.36.0 y polars 2.2.0 con `uv.lock`, Python 3.12 y 3.11 (CI), sobre 589.886 filas reales: validación en 0,12 s; checks por fila con `LazyFrame` y unicidad por varias columnas funcionan. Sin probar: `Decimal` y calendarios |
| 2 | `join_asof` de polars con el caso real (P3 43a) | `transform/align` | pendiente |
| 3 | Varianza con solape; submuestras no solapadas, HAC con corrección de Harvey, Leybourne y Newbold (1997), bootstrap por bloques | ADR 0022 | pendiente |
| 4 | PSI frente a KS y sus umbrales | `monitoring/` | pendiente |
| 5 | Compatibilidad de polars con LightGBM y scikit-learn | `training/` | **resuelta en Linux (CV-9)**, ver abajo; Windows sin probar |
| 6 | Límite `start` de los calendarios | `tools/calendars/` | pendiente |
| 7 | Prueba de scrip con 2 o 3 empresas y test de regresión de `adj_close` entre instantáneas de Yahoo | P2 | **parcial (CV-1)**, ver abajo |
| 8 | Regla del `Close` real de España con las empresas reales del universo y una agrupación conocida | ADR 0013 | pendiente |
| 9 | Acciones en circulación en España (BORME) en 3 a 5 empresas | P4 valoración | pendiente |
| 10 | Taxonomía de CNMV: impuesto sobre beneficios y beneficio antes de impuestos; tasas legales | ROIC | pendiente |
| 11 | Hora oficial de publicación del FX del BCE | P8 | pendiente |
| 12 | ITF: tasas y fechas con fuente oficial | ADR 0028, 0047 | parcial: 0,2 %, > 1.000 M€ al 1-12 anterior y entrada en vigor 2021-01-16 confirmados en fuentes secundarias (2026-11-29); texto del BOE y lista de la AEAT sin leer (el proxy los bloquea); alcance sobre cortos y recompras sin verificar |
| 13 | Cobertura de Bolsamanía fuera del IBEX y composición histórica del Mercado Continuo | ADR 0027 | **parcial (CO-0, 2026-11-30)**: composición histórica gratuita no encontrada; cobertura medida como cota inferior, ver abajo |
| 14 | Serie del IBEX 35 con dividendos: descarga gratuita | P6 benchmark | pendiente |


## Resultados de CV-1 (2026-11-29)
**Verificación 1 (pandera.polars).** Instalado con `uv add "pandera[polars]"` (0.36.0). Los contratos de `prices_daily` y `price_adjustment_events` (`quality/schemas.py`) validan 589.886 filas reales en 0,12 s. Los tests corren en Python 3.11 y 3.12 (CI). No se probaron `Decimal` ni calendarios.

**Verificación 7a (regresión de retornos entre instantáneas).** Existen dos instantáneas de Yahoo (`2026-11-26` y `probe2`), pero ambas son del **mismo día** (probe2, 2026-11-26 15:47 UTC): 276.452 retornos comparados en 49 empresas, 0 distintos a 1e-5, máximo 1,8e-6 (ruido de redondeo). Eso prueba que la descarga es estable en el mismo día, **no** que los retornos sobrevivan a un dividendo posterior (el reescalado retroactivo). Esa prueba exige otra descarga completa tras un ex-dividendo (por ejemplo, una semana después); `compare_snapshot_returns` ya está implementada y probada con fixtures (niveles reescalados, retornos iguales).

**Verificación 7b (scrip y dividendos flexibles, Santander, Iberdrola, Repsol; Yahoo frente a Bolsamanía 2006-12 a 2014-12).** Los escalones de `adj_close/close` de Yahoo se explican por dividendos declarados: 96 de 96 en Santander, 53 en Iberdrola (59 dividendos declarados) y 56 de 56 en Repsol, más los splits declarados (2, 1 y 0). Contra el cierre real de Bolsamanía, el cociente `close_raw / close_split_adjusted` tiene saltos persistentes (más de 3 sesiones) sin evento declarado a ±3 días: 11 en Santander, 7 en Iberdrola (más el split 4:1 del 2007-10-08, que sí está declarado) y 9 en Repsol. Varias fechas coinciden entre las tres (2006-12-05, 2010-09-02, 2011-08-10, 2011-08-17, 2011-09-08), lo que apunta a desfases entre fuentes y no a eventos de cada empresa, pero **la causa no está verificada**. No se confirmó ningún tratamiento de scrip: Yahoo registra en Santander un `split` el mismo día que un dividendo (2011-01-17) y no se pudo contrastar con una fuente oficial. Consecuencia: el retorno de Yahoo puede diferir del retorno total real en esas fechas; se declara en `docs/limitaciones.md`.

## Resultados de CV-9 (2026-11-29)
**Verificación 5 (polars, LightGBM y scikit-learn, sin pandas).** Entorno de `uv.lock`: Python 3.12.3, polars 2.2.0, numpy 2.5.5, scikit-learn 1.9.1, LightGBM 4.7.0, pandas **no instalado**.
- `LGBMRegressor` ajusta y predice con la matriz de `DataFrame.to_numpy()` de polars (`float64`, nulos como NaN) sin importar pandas; el test `test_fit_predict_works_without_pandas` bloquea el módulo `pandas` y pasa. También funcionó pasar el `DataFrame` de polars directamente a `fit`/`predict` en una prueba aparte, pero el código usa la ruta explícita con numpy.
- Compatibilidad con scikit-learn: `sklearn.base.clone` y `get_params` funcionan con el estimador.
- NaN en las features: aceptados sin imputar; las predicciones son finitas.
- Determinismo: con `deterministic=True`, `force_col_wise=True` y semilla fija, dos ajustes dan predicciones idénticas bit a bit (test), y con `n_jobs` 1, 2 y 4 sobre 5.000 filas y 8 features el máximo de la diferencia fue 0,0. Un segundo proceso reprodujo el run de h90 con los mismos números (ver ADR 0046).
- Rendimiento: el run completo de h90 (15 folds, 26.144 filas de test, 1.000 permutaciones y 2.000 remuestreos) tardó unos 9 s en el entorno cloud.
- **Sin verificar:** Windows y el PC de Enrique, otras versiones de LightGBM o scikit-learn, y el determinismo entre plataformas. CI (Python 3.11 y 3.12) ejecuta los tests de `tests/unit/test_lightgbm.py`.

## Verificaciones previas de la fase de señal (FS-0, 2026-11-30)
Resultado de V1 a V6 del plan (`planes/fase2_senal/plan.md`, sección 6). FS-0 no extrae datos, así que solo se cierra lo que se resuelve leyendo código o consultando una fuente.

| V | Verificación | Estado | Evidencia |
|---|---|---|---|
| V1 | ¿Q1/Q3 en el IPP antes de 2021? | **pendiente (FS-1)** | Requiere descargar. Solo se confirma que `cnmv.es/ipps/default.aspx` responde HTTP 200 desde el cloud (2026-11-30). |
| V2 | Reexpresiones y versión original en el IPP | **pendiente (FS-1)** | Requiere descargar. Hasta entonces rige la regla 2 y se anota en `limitaciones.md` si solo hay la última versión. |
| V3 | 10 cierres reales de Bolsamanía contra una fuente independiente | **pendiente (FS-4 o antes)** | Mantiene apagadas las valoraciones (regla 4, ADR 0013). |
| V4 | Acciones en circulación (portada del semestral) para el IBEX | **parcial (2026-12-01)** | El XBRL del IPP no trae recuento de acciones (taxonomías `ipp_ge` 2016 y 2019 y dos instancias reales); sí capital escriturado (`I0161`/`I1161`) y EPS (`I0290`/`I1290`). Vía propuesta: capital ÷ nominal (ADR 0065). Taxonomía 2008 y cobertura en los 1.745 informes sin comprobar. Sigue apagado: faltan datos. |
| V5 | ¿El código de permutación admite varios horizontes? | **resuelta: no** | `evaluation/permutation.py::permutation_test` recibe un `horizon_days` y una señal; baraja cada fecha de forma independiente y devuelve p-valores por horizonte. No hay contraste conjunto. MH-4 debe añadir una permutación compartida entre horizontes o usar Holm (ADR 0050). |
| V6 | Hashes del corte vertical en el PC y en Windows | **pendiente (MH-1)** | Requiere el PC de Enrique; MH-1 lo necesita para comparar antes y después de sacar 90 y 365 del código. |

**Plazos legales de `available_at` (para el retraso conservador).** El plazo de 3 meses del informe del primer semestre (ampliado de 2 a 3 meses por la Ley 11/2015) aparece en la búsqueda; el de 4 meses del informe anual **no se pudo confirmar** y el texto consolidado del BOE (RD 1362/2007 y arts. 99-100 de la Ley 6/2023) no se leyó. Por eso el pre-registro usa `max(122 días, percentil 95 observado)` y lo etiqueta supuesto (ADR 0051).


## Resultados de CO-0 (2026-11-30)
Todo con fuentes gratuitas, sin claves, con límite de tasa (1,2 a 2 s) y parada ante 403/429/5xx; nada se paró. Artefactos en bruto, con sha256, en `/mnt/project-files/datos/raw/ipp/2026-11-30/` (fuera de git). La tabla versionada es `data/reference/ipp_issuers.csv` (437 filas, `confidence = low`, `reviewed = false`).

**(a) Composición histórica gratuita del Mercado Continuo: no encontrada.** Dos búsquedas web (2026-11-30: "composición histórica Mercado Continuo altas bajas" y "BME listado histórico de empresas excluidas") no dan ningún fichero de altas y bajas del Continuo. BME ofrece productos de datos históricos de pago (no consultados: decisión de Enrique, sin pago) y su Protector del Inversor atiende por escrito consultas de cambios históricos de valores. La CNMV publica registros oficiales de mercados (no un histórico de bajas). Bolsamanía lista solo los valores vigentes (`/megabolsa/mercado/MERCADO-CONTINUO`, 200) y no tiene buscador utilizable. **No verificado que no exista**: solo que no la hemos encontrado; la lista de la CNMV y las búsquedas no agotan las fuentes posibles (p. ej. boletines de cotización escaneados, no mirados).

**(b) y (c) Lista de emisores del IPP y cobertura de precios.** El desplegable "Entidades emisoras" de `cnmv.es/ipps/default.aspx` (un POST de WebForms, 200) devuelve **437 filas, no 449** (el 449 del plan viene de `fuentes.md`; la diferencia no está explicada: pudo ser otra fecha o contar de otro modo). Hay 425 NIF únicos (varias filas repiten NIF por taxonomía: General, Sociedades de crédito, Bancos). Es una lista de **emisores que presentan información al IPP**, no de empresas cotizadas: incluye vehículos de preferentes, emisores de deuda, cajas, fundaciones y filiales extranjeras.
- 109 filas se clasifican por regex de nombre como `non_equity_vehicle` y se descartan; quedan **316 NIF `equity_candidate`**. La regex es una heurística no revisada a mano.
- **Yahoo: 102 con serie propia.** Búsqueda por nombre (316 consultas) y cruce con símbolos `.MC`; 99 ya estaban en nuestro conjunto de precios y 3 son nuevos: `ARM.MC` (Árima, desde 2018-10-21, 424 filas), `CMO.MC` (Cementos Molins, 228 filas desde 2007-12-31, 52 con volumen) y `YTRM.MC` (Torimbia, 332 filas desde 2020-07-26, 74 con volumen). Los dos últimos son series muy ralas: Yahoo no es un historial completo de negociación para valores ilíquidos. Dos coincidencias de emisores marcados "absorbida" eran el símbolo de la sucesora (Amadeus, Metrovacesa) y se descartaron.
- **Bolsamanía: 56 con filas reales, cota inferior.** Para los 212 sin símbolo `.MC` se probaron hasta 5 slugs derivados del nombre (91 páginas existentes); se pidió un tramo de 91 días en hasta 7 anclas (marzo de 2007, 2010, 2013, 2016, 2019, 2022 y 2025) y se paró en la primera con filas. 56 tienen filas (36 en la ancla de 2007, 6 en 2010, 3 en 2013, 8 en 2016 y 3 en 2022; 16 de ellos ya estaban en `bolsamania_slugs.csv`, así que **40 son nuevos**); 15 tienen página sin filas en ninguna ancla (pueden tener datos entre anclas); **20 son slugs ambiguos** (genéricos o de otra entidad: `CEMENTOS`, `INVERSIONES`, `ESPANOLA`, `NAVIERA`, `OPEN`, `TELEFONICA`, `REPSOL`, `CAIXABANK`, `ACCIONA`, `PRISA`, `DEXIA`, `BARCLAYS`, `DEUTSCHE-BANK`, `DS-SMITH`) y no se cuentan; 121 sin slug adivinable. Que el slug no se adivine no prueba que no haya página: sin buscador no hay forma de descubrirlos.
- **136 sin precio hallado** (cota superior de la pérdida, porque hay emisores nunca cotizados, y cota inferior de lo que existe, porque faltan slugs).
- **Emisores marcados absorbidos, en liquidación, liquidados, extinguidos o dados de baja (40):** 17 con precios propios en Bolsamanía, 19 sin precio hallado, 1 ambiguo y 2 con símbolo de sucesora descartado; es decir, **entre 19 (48 %) y 22 (55 %) de las 40 salidas visibles en la lista no tienen precio gratuito propio localizado** (22 si se cuentan los ambiguos y las sucesoras). Esto cuantifica el sesgo de supervivencia reforzado del Continuo, no lo corrige.
- **Bolsamanía no trae volumen ni `adj_close`** (cabecera: Fecha, Precio, Variación %, Máximo, Mínimo, Apertura). Los 56 valores de Bolsamanía no pueden pasar un filtro de liquidez de precio × volumen: o se excluyen (y el sesgo sigue) o se decide otra regla (CO-1).

**(d) Volumen para el filtro de liquidez.** Yahoo da volumen para los 117 valores descargados (5,3 % de filas con volumen cero, 0,02 % nulo). Mediana de 60 sesiones de `close_split_adjusted × volume` (nominal, EUR, sin ajustar por inflación), último valor de junio de cada año, sobre los 117 valores de Yahoo **que hoy existen o salieron del IBEX con serie**; las deslistadas que nunca fueron IBEX faltan:

| Año (30 jun) | Con precio | Mediana 60 sesiones de precio × volumen ≥ 1 M€ | ≥ 100 k€ |
|---|---|---|---|
| 2000 | 39 | 16 | 28 |
| 2001 | 43 | 19 | 31 |
| 2002 | 51 | 22 | 38 |
| 2003 | 54 | 23 | 35 |
| 2004 | 55 | 26 | 39 |
| 2005 | 56 | 31 | 44 |
| 2006 | 61 | 35 | 53 |
| 2007 | 69 | 49 | 62 |
| 2008 | 77 | 41 | 63 |
| 2009 | 77 | 38 | 56 |
| 2010 | 79 | 36 | 55 |
| 2011 | 82 | 36 | 52 |
| 2012 | 83 | 34 | 48 |
| 2013 | 83 | 36 | 50 |
| 2014 | 85 | 46 | 62 |
| 2015 | 90 | 47 | 66 |
| 2016 | 94 | 43 | 63 |
| 2017 | 99 | 50 | 71 |
| 2018 | 101 | 57 | 80 |
| 2019 | 103 | 48 | 72 |
| 2020 | 103 | 50 | 75 |
| 2021 | 108 | 49 | 78 |
| 2022 | 109 | 51 | 73 |
| 2023 | 110 | 45 | 70 |
| 2024 | 111 | 47 | 75 |
| 2025 | 114 | 54 | 82 |
| 2026 | 116 | 56 | 83 |

**Lectura para CO-1.** (1) No hay composición histórica gratuita encontrada: la regla de liquidez point-in-time sigue siendo la única vía mecánica. (2) Con umbral de 1 M€ el universo líquido es de 16 valores en 2000, 35 en 2006, 36 a 50 en 2010-2017 y 45 a 57 desde 2018, es decir, entre un 41 % y un 71 % de los valores con precio en cada junio (2007 el máximo): el MDE de 0,107 a h90 (ADR 0036, líquidas) es el relevante. (3) Los valores que Yahoo conserva sesgan hacia supervivientes; los 40 de Bolsamanía añadirían salidas pero sin volumen. (4) Sin cambio en las decisiones de P1-0: este resultado no baja el MDE.

**Sin verificar.** Que `confidence = low` en todo el CSV; que los 3 símbolos nuevos de Yahoo sean la misma empresa durante todo el historial (reutilización de tickers, ADR 0033); que las 56 series de Bolsamanía cubran más allá de la ancla en que se vieron; una fuente de volumen para los deslistados.
