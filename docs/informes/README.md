# Informes
Informes reproducibles de cada fase, con tablas por horizonte y la etiqueta de resultado (ADR 0019). Cada uno cita el run que lo generó.
- `p1_0/`: informe de P1-0 y registro del go/no-go 1.
- `cv3/`: cobertura de las ocho features técnicas (CV-3): nulos por feature, año y `price_quality`, y filas utilizables por horizonte. Regenerar con `stockpredictor report-features-coverage --interim-dir data/interim/prices/<hash>`.
- `fs1/`: cobertura del IPP de la CNMV (FS-1): documentos, taxonomías por época, retraso de publicación y cobertura del IBEX. Regenerar con `stockpredictor report-fundamentals-cnmv --snapshot <id>`.
- `fs4/`: cobertura, colinealidad, VIF y factores efectivos de las features de fundamentales (FS-4). Regenerar con `stockpredictor report-fundamentals-features --fundamentals-dir data/interim/fundamentals/<hash> --prices-dir data/interim/prices/<hash>`.
