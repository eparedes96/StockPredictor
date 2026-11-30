# ADR 0052: Costes y rotación por horizonte (MH-3) (2026-11-30)
**Estado.** Aceptado por el coordinador (delegado); pendiente de revisión de Enrique.

**Contexto.** El ADR 0050 condiciona entrenar h30 y h182 a que MH-2 los declare viables y a que "MH-3 muestre que el coste no se come la ventaja bruta de la baseline". El ADR 0047 fijó el diseño de costes y liquidez del corte vertical (rebalanceo mensual); falta saber qué ocurre cuando la tenencia sigue al horizonte. Sin entrenar nada: no hay hashes de modelo ni gasto de presupuesto (ADR 0050).

**Decisión.** `stockpredictor report-mh3` (`evaluation/mh3.py`, `evaluation/mh3_run.py`), sobre el interim de precios y reutilizando `evaluation/backtest.py`:
- **Reglas.** Las tres baselines transversales (reversión 1m, baja volatilidad 60, momentum 12-1) con el **tercil alto, solo largos, equiponderado**, contra la equiponderada del universo elegible con el mismo calendario.
- **Calendario.** Tenencia = horizonte: rebalanceo cuando la entrada (`t+1`) dista ≥ N días naturales de la anterior, sobre las fechas de decisión de `horizons.yaml` (la tenencia real media se informa; h365 mensual da ≈ 374 días). Sin solape.
- **Ventana.** Fuera de muestra del walk-forward (train 8 años, embargo 5 sesiones, reserva de 3 años intacta, ADR 0021): la de P1-0 y MH-2. El test final no se abre.
- **Costes.** Los pre-registrados (10/25/50 pb por lado, ITF 0,2 % en compras, regímenes `epoch` y `today`), liquidez de 1 M EUR. Sin cambios de umbrales.
- **Break-even.** pb por lado a los que se anula la media de (cartera − equiponderada) por periodo; la rotación de la referencia se descuenta. Se da también frente a efectivo. Lineal en el coste, sin simulación adicional.
- **Rotación.** Unidireccional por rebalanceo y anual, excluyendo la compra inicial; los costes sí la incluyen.

**Resultado (IBEX, con sesgo de supervivencia, supuesto, descriptivo).** Con el interim `143fa5ab0f3395d1`: rotación anual del tercil alto de 2,2-2,3 (h30; 7,4 en reversión 1m), 1,5-2,9 (h90), 0,8-1,5 (h182) y 0,4-0,7 (h365), frente a 0,35 / 0,24 / 0,18 / 0,13 de la equiponderada. La ventaja bruta sobre la equiponderada no se distingue de cero en ninguna de las 12 celdas (|t| < 2; el máximo es 1,08). Break-even frente a la equiponderada, sin ITF: h30 reversión 1m **5 pb** (pierde la ventaja con el escenario bajo de 10 pb), h30 baja volatilidad 67 pb y momentum 20 pb; h90 48-83 pb; h182 36-55 pb (momentum sin ventaja bruta); h365 65 pb solo en momentum, el resto sin ventaja bruta. Cifras completas en `docs/informes/mh3/`.

**Lectura para ADR 0050.** Con los escenarios pre-registrados, h30 deja de ser interesante para la reversión 1m (la baseline natural a h30 del plan) y apenas aguanta con baja volatilidad; el ITF desplaza el break-even solo unos pb. h182 conserva colchón con baja volatilidad y reversión (≥ 36 pb) pero con ventaja bruta no distinguible de cero. El informe **no decide** si h30/h182 se entrenan: eso depende también de la potencia (MDE h30 0,068, h182 0,177) y se decide en FS-5/MH-4.

**Alternativas.** Rebalanceo mensual fijo en todos los horizontes (el de CV-10): rotación comparable pero sin relación con la etiqueta. Tramos solapados tipo Jegadeesh-Titman: menos rotación a h90 y superiores, dejan de ser periodos independientes; quedan como mejora. Cartera del Ridge: no existe a h30 y h182 (no se entrenan); FS-5 hereda este cuadro para los candidatos nuevos.

**Consecuencias.**
- No es un contraste ni una selección: 4 horizontes × 3 señales sin corrección por familia (la corrección es de MH-4).
- Pocos periodos (n = 163, 61, 29, 13): los errores típicos de la ventaja son grandes; un break-even con |t| < 2 no es un colchón demostrado.
- Sesgos a favor: supervivencia del universo y exclusión de nombres sin precio. No modelados: préstamo, financiación, retenciones, impacto por tamaño.
- Sin verificar: ITF (solo fuentes secundarias, ADR 0047), nivel de los pb y que `close_split_adjusted × volume` sea el valor negociado. Las cifras se reproducen en el cloud; no se han repetido en el PC de Enrique.
