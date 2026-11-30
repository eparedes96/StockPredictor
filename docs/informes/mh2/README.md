# MH-2: potencia medida a h30 y h182 (IBEX, solo precios)
**Con sesgo de supervivencia (sin deslistadas).** Yahoo `adj_close`, instantánea `2026-11-26` (sha256 `d7e2fb40aee2…`, el mismo de P1-0). Generado con `stockpredictor report-mh2 --snapshot 2026-11-26` (mismo código que P1-0, `evaluation/p1_0.py`; horizontes y muestreo en `evaluation/mh2.py`: h30 semanal, h90 semanal, h182 mensual, h365 mensual). `informe.md` es el informe completo de P1-0 regenerado con cuatro horizontes (su título dice P1-0; `run.json` guarda el commit padre del código de MH-2). Todo es exploratorio para h30 y h182 (ADR 0050).

| H | N_eff (8 años, con reserva) | Viabilidad (ADR 0007) | MDE titular | MDE por baseline | Etiqueta (ADR 0019) |
|---|---|---|---|---|---|
| h30 | 164 | viable | 0,068 | 0,057 a 0,076 | no concluyente |
| h90 | 62 | viable | 0,116 | 0,091 a 0,128 | no concluyente |
| h182 | 30 | viable | 0,177 | 0,126 a 0,185 | no concluyente |
| h365 | 13 | viable | 0,258 | 0,234 a 0,283 | no concluyente |

- **Reproducción:** h90 y h365 coinciden con `docs/informes/p1_0/` en las 30 filas comparadas (RankIC, SE, MDE, N_eff) con tolerancia 1e-9 (`reproduction.csv`).
- Ningún horizonte llega a MDE ≤ 0,05. h30 es el que más se acerca (0,068; el mejor baseline, reversión a 1 mes, 0,057) pero sigue sin detectar un efecto de 0,05.
- h182 tiene 30 ventanas disjuntas: viable por ADR 0007 (la expectativa del plan era ~31). La viabilidad solo habilita entrenar; MH-3 (costes) decide si h30 compensa.
- `permutacion.csv` trae p-valores sin corregir por horizonte ni señal; no son evidencia (la corrección por familia es MH-4, ADR 0050).
- La frecuencia mensual de h182 es la propuesta del plan, no está calibrada; con semanal subiría el número de fechas, no el N_eff.
