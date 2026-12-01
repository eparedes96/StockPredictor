# ADR 0054: Extractor del IPP de la CNMV (FS-1) (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique.

**Contexto.** FS-1 descarga a `raw` las cuentas semestrales de los emisores del IPP (`cnmv.es/ipps/default.aspx`, WebForms). El plan (sección 4) dejaba por verificar tres cosas: V1 (¿hay trimestres antes de 2021?), V2 (¿se conserva la versión original tras una reexpresión?) y si las cifras son estructuradas en todas las épocas.

**Decisión.**
- Extractor reanudable `stockpredictor extract-fundamentals-cnmv` (`extraction/cnmv_ipp*.py`). Flujo: GET, POST modo "entidades emisoras", un POST por emisor (el estado de formulario base se reutiliza; si la respuesta es anómala se renueva una vez y se guarda en `anomalies/`), un GET de `detalleifialdia.aspx?nreg=` por periodo (fecha de publicación = `available_at`) y un GET del XBRL de instancia. Todo en `raw/fundamentals/cnmv/<instantánea>/` con manifiesto, sha256, gzip determinista, límite de tasa (1,0 a 1,5 s), backoff ante 429/5xx y **parada tras 3 fallos consecutivos** (sin evasión de controles). Un 400 en la página de detalle es el estado definitivo `no_detail`.
- `report-fundamentals-cnmv` escanea el XBRL (hechos, taxonomía) sin interpretar conceptos (eso es FS-2) y mide la cobertura del IBEX.
- Un semestre cuenta como cubierto si hay XBRL con hechos numéricos y una publicación leída del detalle **posterior o igual al fin de periodo** (ocho filas del IPP, entre ellas Ebro 2024-S1 y Merlin 2014-S1, traen una publicación anterior al cierre: se descartan como error de la fuente).
- Emisor → `company_id` provisional en `data/reference/cnmv_issuers.csv` (cotejo por nombre, `reviewed = false`; se revisa en FS-2).

**Resultados medidos (instantánea 2026-11-30, los 437 emisores; informe en `docs/informes/fs1/`).**
- La lista tiene **437** emisores (los "449" del plan incluían otros desplegables). Periodos: solo `Primer/Segundo Semestre AAAA`. **V1: no hay trimestres** en el IPP.
- XBRL con detalle y fecha de publicación **solo desde 2008-S1**; los periodos 2005 a 2007-S2 devuelven 400 en el detalle (1.314 de 7.887 documentos con detalle legible; el resto, 6.573, tiene XBRL, de 372 emisores). Hay ejercicios no naturales (Inditex cierra el 31 de enero y el 31 de julio).
- **V2: casi sin evidencia.** Solo un par emisor × cierre tiene dos `nreg` (Bankinter Emisiones, 2008-S2: publicados el 2009-04-21 y el 2009-10-05, mismo número de hechos): el IPP conserva al menos esa doble presentación, pero con un solo caso, no emisor del IBEX y sin comparar cifras, no se puede afirmar que conserve la original tras una reexpresión. `first_release_value` no se puede dar por construible desde esta fuente y la cifra de un `nreg` puede ser ya reexpresada (se anota en `docs/limitaciones.md`).
- Taxonomías por época y tipo (GE, EN, SE): `ipp-gen/enc/seg-2008-01-01` (2008-2017), `ipp_{ge,en,se}_2016-06-01` (2016-2018) y `ipp_{ge,en,se}_2019-01-01` (2018 en adelante). Tres familias por tipo: el mapa a conceptos canónicos es trabajo de FS-2.
- Retraso de publicación sobre el fin de periodo (6.574 documentos): p5 25, mediana 58, p95 119, máximo 639 días (solo IBEX, 1.730 documentos: p95 60). Con todos los emisores el p95 queda muy cerca del suelo de 122 días de ADR 0051; sigue mandando el máximo de ambos. Ocho filas traen una publicación anterior al cierre (errores de la fuente) y se descartan.
- **Cobertura IBEX (criterio de parada, ADR 0051):** de 48 miembros evaluables (≥ 8 semestres de pertenencia desde 2008), **3 (6 %) no llegan a 4 años con `available_at` real**: ArcelorMittal (sin periodos XBRL en el IPP), Gas Natural/Naturgy e IAG (no están en la lista de emisores). Muy por debajo de 1/3: **no se activa la parada**. NH Hoteles, Sogecable y Cintra tampoco están, pero no son evaluables.
- Un XBRL (Elecnor 2012-S1, `nreg` 2012107047) responde 200 con cuerpo vacío de forma reproducible: estado definitivo `empty_xbrl`, sin cifras.
- Coste: unos 5 documentos por minuto desde el cloud (11.099 pedidos en ~6 h de reloj); los bancos publican XBRL de hasta ~49 MB comprimidos. La instantánea completa ocupa varios GB en `raw` (fuera de git).

**Alternativas.** Reducir a anual (innecesario: cobertura suficiente); SEC en F2 (no cubre las españolas pequeñas); descargar solo el IBEX (descartado por el coordinador: coste marginal bajo y el Continuo lo necesita).

**Consecuencias.** FS-2 puede empezar con 2008-S1 como inicio efectivo. Los miembros del IBEX anteriores a 2008 y los tres sin cobertura quedan sin fundamentales (NaN con indicador); más sesgo de supervivencia, que se declara. Una circular de la CNMV en consulta (2026) podría cambiar el formato de los periodos futuros.
