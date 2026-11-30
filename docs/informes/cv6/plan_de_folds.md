# CV-6: plan de folds walk-forward (diagrama)

**Calendario sintético de días laborables 2000-01-03 a 2026-11-26** (el rango del P1-0), no datos de precios: el plan solo depende del calendario de sesiones y de las cantidades de `preregistered.yaml`. Con los datos reales del IBEX el plan cambia solo por los huecos de sesiones. Cada carácter es un trimestre: `T` train, `E` test, `R` reserva global (ADR 0021), `-` purga + embargo o fechas que no se usan. Los folds son expansivos (el train empieza en 2000). Resultados con sesgo de supervivencia no aplican: aquí no hay resultados, solo calendario.

El primer fold reproduce los límites de P1-0: test desde 2008-04-11 (h90) y 2009-01-30 (h365).

## h90 (fechas weekly)

Reserva desde 2023-11-26; última fecha de desarrollo 2023-08-18; 15 folds.

```
año  0   1   2   3   4   5   6   7   8   9   10  11  12  13  14  15  16  17  18  19  20  21  22  23  24  25  26  
f0   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE---------------------------------------------------------RRRRRRRRRRRRR
f1   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-----------------------------------------------------RRRRRRRRRRRRR
f2   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-------------------------------------------------RRRRRRRRRRRRR
f3   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE---------------------------------------------RRRRRRRRRRRRR
f4   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-----------------------------------------RRRRRRRRRRRRR
f5   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-------------------------------------RRRRRRRRRRRRR
f6   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE---------------------------------RRRRRRRRRRRRR
f7   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-----------------------------RRRRRRRRRRRRR
f8   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEE--------------------------RRRRRRRRRRRRR
f9   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE---------------------RRRRRRRRRRRRR
f10  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-----------------RRRRRRRRRRRRR
f11  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-------------RRRRRRRRRRRRR
f12  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE---------RRRRRRRRRRRRR
f13  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEE-----RRRRRRRRRRRRR
f14  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT-EEEEEERRRRRRRRRRRRR
res  ...............................................................................................RRRRRRRRRRRRR
```

| fold | último train | primer test | último test | fechas train | fechas test | N_eff | N_eff mín-máx |
|---|---|---|---|---|---|---|---|
| 0 | 2007-12-28 | 2008-04-11 | 2009-04-03 | 417 | 52 | 4 | 4-4 |
| 1 | 2008-12-26 | 2009-04-10 | 2010-04-02 | 469 | 52 | 4 | 4-4 |
| 2 | 2009-12-25 | 2010-04-09 | 2011-04-01 | 521 | 52 | 4 | 4-4 |
| 3 | 2010-12-24 | 2011-04-08 | 2012-04-06 | 573 | 53 | 4 | 4-5 |
| 4 | 2011-12-30 | 2012-04-13 | 2013-04-05 | 626 | 52 | 4 | 4-4 |
| 5 | 2012-12-28 | 2013-04-12 | 2014-04-04 | 678 | 52 | 4 | 4-4 |
| 6 | 2013-12-27 | 2014-04-11 | 2015-04-03 | 730 | 52 | 4 | 4-4 |
| 7 | 2014-12-26 | 2015-04-10 | 2016-04-01 | 782 | 52 | 4 | 4-4 |
| 8 | 2015-12-25 | 2016-04-08 | 2017-03-31 | 834 | 52 | 4 | 4-4 |
| 9 | 2016-12-23 | 2017-04-07 | 2018-04-06 | 886 | 53 | 4 | 4-5 |
| 10 | 2017-12-29 | 2018-04-13 | 2019-04-05 | 939 | 52 | 4 | 4-4 |
| 11 | 2018-12-28 | 2019-04-12 | 2020-04-03 | 991 | 52 | 4 | 4-4 |
| 12 | 2019-12-27 | 2020-04-10 | 2021-04-02 | 1043 | 52 | 4 | 4-4 |
| 13 | 2020-12-25 | 2021-04-09 | 2022-04-01 | 1095 | 52 | 4 | 4-4 |
| 14 | 2021-12-24 | 2022-04-08 | 2023-08-18 | 1147 | 72 | 6 | 5-6 |

## h365 (fechas monthly)

Reserva desde 2023-11-26; última fecha de desarrollo 2022-10-31; 13 folds.

```
año  0   1   2   3   4   5   6   7   8   9   10  11  12  13  14  15  16  17  18  19  20  21  22  23  24  25  26  
f0   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-------------------------------------------------------RRRRRRRRRRRRR
f1   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE---------------------------------------------------RRRRRRRRRRRRR
f2   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-----------------------------------------------RRRRRRRRRRRRR
f3   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-------------------------------------------RRRRRRRRRRRRR
f4   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE---------------------------------------RRRRRRRRRRRRR
f5   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-----------------------------------RRRRRRRRRRRRR
f6   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-------------------------------RRRRRRRRRRRRR
f7   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE---------------------------RRRRRRRRRRRRR
f8   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-----------------------RRRRRRRRRRRRR
f9   TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-------------------RRRRRRRRRRRRR
f10  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE---------------RRRRRRRRRRRRR
f11  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEE-----------RRRRRRRRRRRRR
f12  TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT----EEEEEEEE---RRRRRRRRRRRRR
res  ...............................................................................................RRRRRRRRRRRRR
```

| fold | último train | primer test | último test | fechas train | fechas test | N_eff | N_eff mín-máx |
|---|---|---|---|---|---|---|---|
| 0 | 2007-12-31 | 2009-01-30 | 2009-12-31 | 96 | 12 | 1 | 1-1 |
| 1 | 2008-11-28 | 2010-01-29 | 2010-12-31 | 107 | 12 | 1 | 1-1 |
| 2 | 2009-12-31 | 2011-01-31 | 2011-12-30 | 120 | 12 | 1 | 1-1 |
| 3 | 2010-11-30 | 2012-01-31 | 2012-12-31 | 131 | 12 | 1 | 1-1 |
| 4 | 2011-11-30 | 2013-01-31 | 2013-12-31 | 143 | 12 | 1 | 1-1 |
| 5 | 2012-11-30 | 2014-01-31 | 2014-12-31 | 155 | 12 | 1 | 1-1 |
| 6 | 2013-11-29 | 2015-01-30 | 2015-12-31 | 167 | 12 | 1 | 1-1 |
| 7 | 2014-11-28 | 2016-01-29 | 2016-12-30 | 179 | 12 | 1 | 1-1 |
| 8 | 2015-12-31 | 2017-01-31 | 2017-12-29 | 192 | 12 | 1 | 1-1 |
| 9 | 2016-11-30 | 2018-01-31 | 2018-12-31 | 203 | 12 | 1 | 1-1 |
| 10 | 2017-11-30 | 2019-01-31 | 2019-12-31 | 215 | 12 | 1 | 1-1 |
| 11 | 2018-11-30 | 2020-01-31 | 2020-12-31 | 227 | 12 | 1 | 1-1 |
| 12 | 2019-12-31 | 2021-01-29 | 2022-10-31 | 240 | 22 | 2 | 1-2 |

## Lectura
- **N_eff por fold es minúsculo** (4 a h90, 1 a h365): un fold de un año contiene cuatro ventanas de 90 días y una de 365. Ningún estadístico por fold es interpretable; la evaluación debe agrupar las predicciones de todos los folds (N_eff agrupado de P1-0: 62 a h90 y 13 a h365 con reserva).
- El último fold absorbe el resto del desarrollo (de 1 a 2 años) para no dejar un bloque de test menor que `min_test_years`.
- A h365 la purga deja ~1 año sin usar entre train y test de cada fold; es el coste de las etiquetas solapadas, no un error.
