# ADR 0060: Curva de horizontes de MH-4 y gasto de hashes (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. Ejecuta el punto 3 del ADR 0050 y la sección `phase2_signal.multiplicity.horizon_curve` del ADR 0051; no cambia ninguna cantidad pre-registrada.

**Contexto.** Tras FS-5 (ADR 0059: los fundamentales no aportan sobre baja volatilidad 60), MH-4 sigue solo con precio. Hashes antes de MH-4: h90 7/10 y h365 5/10 (los 3 restantes por horizonte están reservados a CO-2, ADR 0050); h30 y h182, 0/4 exploratorios.

**Decisión.** `stockpredictor report-horizon-curve` (`training/mh4.py`, `evaluation/horizon_curve.py`):
- **Candidato.** `ridge_price` (8 features de precio, rejilla de alfa fija) más las tres baselines transversales, sobre las mismas filas de test. A h90 y h365 el hash es el de FS-5 (`decf16351a335557`, `6c28ae57aa840d8d`): **0 hashes nuevos**; el código lo exige (un hash nuevo en un horizonte confirmatorio falla). A h30 y h182, un hash cada uno (`27dd2efdf3c5129b`, `18dcee74d0156a57`), dentro del techo exploratorio de 4. Tras MH-4: h30 1/4, h90 7/10, h182 1/4, h365 5/10.
- **Por qué se entrenan h30 y h182.** MH-2 los declara viables (N_eff 163 y 30, ≥ 10 ventanas) y MH-3 deja a baja volatilidad 60 con break-even de 67 y 36-55 pb, por encima del escenario alto de 50 pb a h30 y por encima del medio (25 pb) a h182. Con las filas del Ridge (MH-4) el break-even de baja volatilidad es 63 pb a h30 y 22 pb a h182: a h182 queda por debajo del escenario medio, así que h182 es el horizonte más débil en términos de coste. El ADR 0052 pide que el coste "no anule la ventaja bruta"; esta es una lectura (la ventaja bruta no se distingue de cero en ninguna celda de MH-3). Si Enrique prefiere la lectura estricta, h30 y h182 se archivan sin entrenar y el coste fue 2 hashes exploratorios.
- **Corrección por familia.** Máximo-t de un paso (Romano-Wolf) por bootstrap conjunto de bloques de meses sobre los IC de los cuatro horizontes de cada señal, con el error típico = el mayor entre el del bootstrap y el de las submuestras no solapadas (ADR 0022). La primera versión usaba solo el del bootstrap y dio un p corregido (0,026) menor que el principal (0,50) en reversión 1m a h182, porque el bootstrap de un paso infraestima el error típico (0,012 frente a 0,043); se corrigió antes de publicar. Fallback pre-registrado, Holm sobre los cuatro p principales. Se descartó la permutación de nombres compartida porque su varianza nula está subestimada con etiquetas solapadas (`permutation.py`).
- **Contrastes efectivos.** Autovalores de la correlación entre horizontes del IC mensual (Li-Ji).
- **Cartera.** Misma que MH-3 (tercil alto, tenencia = horizonte, costes pre-registrados).

**Resultado (con sesgo de supervivencia, supuesto, descriptivo).** Ninguna celda es hallazgo: todas "no concluyente" por diseño y ningún `p` corregido < 0,05. `ridge_price` no mejora a baja volatilidad 60 en ningún horizonte (RankIC 0,019 / 0,046 / 0,047 / 0,056 frente a 0,019 / 0,030 / 0,024 / 0,049). Contrastes efectivos ≈ 3 de 4. Cifras en `docs/informes/mh4/`.

**Alternativas.** Holm solo (más simple, ignora la correlación entre horizontes). Gastar un hash de reserva en h90 (sin margen para CO-2). No entrenar h30 y h182.

**Consecuencias.**
- CO-2 conserva 3 hashes por horizonte confirmatorio (h90 llega a 10/10).
- El máximo-t es aproximado con ~13 ventanas independientes a h365; las 4 señales no se corrigen entre sí.
- Los cuatro horizontes comparten ciclo y datos: la curva no es evidencia independiente por horizonte.
- Sin verificar: reproducción en el PC con Windows (V6).
