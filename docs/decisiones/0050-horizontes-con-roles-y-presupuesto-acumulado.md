# ADR 0050: Horizontes con roles y presupuesto de pruebas acumulado (modifica 0030 y 0038) (2026-11-30)
**Estado.** Aceptado por el coordinador por delegación de Enrique (2026-11-30); pendiente de revisión de Enrique. Modifica los ADR 0030 (horizontes activos) y 0038 (presupuesto de 6 hashes por horizonte). La regla 5 (timing y target) y `y_cs` (ADR 0029) no cambian.

**Contexto.** El ADR 0030 fijó `horizons.yaml = [90, 365]`; el ADR 0038 fijó 6 hashes por horizonte, de los que se han gastado 4 en h90 y 2 en h365 (CV-11). Un sistema multihorizonte multiplica candidatos × horizontes y exige una familia de contrastes declarada; si no, la probabilidad de que alguna celda salga "significativa" por azar sube sin que nadie lo vea. Además, el walk-forward ya se ha mirado con esos hashes: un candidato nuevo sobre los mismos años tiene "garden of forking paths" aunque el test final siga cerrado.

**Decisión.**
1. **Roles.** `confirmatory`: h90 (primario, ADR 0038) y h365. `exploratory`: h30 y h182 (26 semanas). `descriptive`: h1500 (estadística, sin modelo). Solo los confirmatorios pueden sostener una afirmación de superioridad. h30 y h182 se entrenan solo si MH-2 los declara viables (ADR 0007, ≥ 10 ventanas) y MH-3 muestra que el coste no anula la ventaja bruta de la baseline. `configs/horizons.yaml` incorpora `role` y `decision_date_sampling` por horizonte en MH-1; mientras tanto el rol vive en `preregistered.yaml`.
2. **Presupuesto acumulado.** El presupuesto no se reinicia: cuenta lo gastado en el corte vertical. Techo de **10 hashes por horizonte confirmatorio** (más diluiría la corrección). Reparto planificado por horizonte: 3 en FS-5 (`ridge_fund`, `ridge_price_fund` y 1 de reserva) y 3 en CO-2 (los mismos candidatos en el Continuo; **cambiar de universo cuenta como hash nuevo** porque comparte periodo y ciclo). Total: h90 = 4 + 6 = 10 (sin margen), h365 = 2 + 6 = 8. Exploratorios: 4 por horizonte. Superar el techo exige ADR nuevo.
3. **Curva de horizontes (MH-4).** Contraste de máximo por permutación de bloques de fechas sobre {30, 90, 182, 365} (los IC de cada horizonte están correlacionados porque los targets solapan); si no se implementa, Holm sobre los horizontes. Se muestran valores corregidos y sin corregir y no se presenta ninguna celda sin el corregido.
4. **Código.** Ningún 90 ni 365 fijado fuera de `configs/` (test en MH-1).

**Alternativas.** Mantener solo 90 y 365 (más simple; no cumple lo pedido por Enrique). Promover todos los horizontes a confirmatorios (dispara los falsos positivos con N_eff ≈ 13 a h365 y ≈ 31 a h182). Reiniciar los trials (ocultaría los ya gastados). Tope de 8 en lugar de 10 (dejaba h90 con solo 4 nuevos y no permitía repetir en el Continuo).

**Consecuencias.**
- h90 queda sin ningún hash de margen tras CO-2: cualquier reejecución con config distinta exige ADR.
- **V5 (verificado leyendo el código):** `evaluation/permutation.py::permutation_test` trabaja con un horizonte y una señal por llamada y baraja cada fecha de forma independiente, así que **no admite un contraste conjunto entre horizontes**. MH-4 debe añadir una permutación compartida (la misma permutación de nombres por fecha aplicada al `y_cs` de todos los horizontes); si no queda lista, se usa Holm y se dice.
- Hay 90 y 365 fijados en `cli.py` (`--horizons` por defecto), `evaluation/p1_0.py`, `evaluation/reports.py` y textos de informes; MH-1 los saca a configuración.
- Lo no verificado: que 3 hashes por fase basten; si no, el presupuesto se agota antes de CO-2 y se aplica la parada (b) del plan.
