# experiments/
Registro de lo que **entrena, evalúa o consulta el test** (ADR 0015). Es evidencia: se versiona o se respalda, y **no se purga** si respalda un modelo registrado o una consulta al test.

- `test_access_log.csv`: una fila por consulta al test final (ADR 0021). Un candidato se toca una vez; cada consulta cuenta para la deflación Bonferroni por hashes.
- `promotions_log.csv`: promociones y rollbacks de champion (asistidas; ver `docs/mlops.md`).
- `trials_log.csv`: un hash de configuración por fila y (universo, horizonte); el presupuesto máximo es `max_config_hashes_per_horizon` (ADR 0038 y 0045). Repetir un hash no gasta; uno nuevo con el presupuesto agotado falla.
- `cv8_<universo>_h<N>_<principal|ablación>_<hash>/`: un run de `train-eval` (CV-8) con `run.json` (hash de datos, commit, configuración, semillas, métricas), `informe.md` y `folds.csv`; `predictions.parquet` queda fuera de git.
- `cv9_<universo>_h<N>_lightgbm_fixed_smoke_<hash>/`: la prueba de interfaz de LightGBM (CV-9, ADR 0046); mismo contenido que un run de CV-8, sin comparaciones confirmatorias ni challenger.

Los resúmenes de ejecución de las etapas del pipeline (`fetch`, `transform`, `features`, `dataset`, `predict`, `monitor`, calidad) van en `runs/`, no aquí.

CV-11 (ADR 0048): réplica a h365 de CV-9 (`cv9_ibex35_h365_lightgbm_fixed_smoke_*`) y de CV-10 (`cv10_ibex35_h365_*`). El informe del corte vertical vive en `docs/informes/corte_vertical/`.

MH-4 (ADR 0060): `mh4_<universo>_h<N>_<hash>/` con `run.json` y `predictions.parquet` (fuera de git) de `ridge_price` en h30, h90, h182 y h365. A h90 y h365 reutiliza los hashes de FS-5 (sin gasto); h30 y h182 gastan un hash exploratorio cada uno.
