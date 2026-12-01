# Informe FS-1: IPP de la CNMV, instantánea `2026-11-30`

- Emisores en la lista: 437; con algún periodo descargado: 437.
- Documentos (emisor × semestre): 7888; con XBRL: 6573.

## Estado de los documentos

| detail_status | xbrl_status | len |
|---|---|---|
| ok | ok | 6573 |
| no_detail |  | 1314 |
| ok | empty_xbrl | 1 |

## V1: ¿hay periodos distintos del semestre?

Etiquetas de periodo distintas en el desplegable del IPP (año sustituido por AAAA): `Primer Semestre AAAA`, `Segundo Semestre AAAA`.

## Documentos por ejercicio

| fiscal_year | documents | with_xbrl | no_detail |
|---|---|---|---|
| 2005 | 444 | 0 | 444 |
| 2006 | 438 | 0 | 438 |
| 2007 | 416 | 0 | 416 |
| 2008 | 556 | 543 | 13 |
| 2009 | 528 | 528 | 0 |
| 2010 | 506 | 506 | 0 |
| 2011 | 472 | 472 | 0 |
| 2012 | 465 | 464 | 0 |
| 2013 | 403 | 403 | 0 |
| 2014 | 380 | 378 | 2 |
| 2015 | 346 | 346 | 0 |
| 2016 | 325 | 325 | 0 |
| 2017 | 310 | 310 | 0 |
| 2018 | 299 | 299 | 0 |
| 2019 | 290 | 290 | 0 |
| 2020 | 286 | 286 | 0 |
| 2021 | 276 | 276 | 0 |
| 2022 | 267 | 267 | 0 |
| 2023 | 259 | 259 | 0 |
| 2024 | 256 | 256 | 0 |
| 2025 | 248 | 248 | 0 |
| 2026 | 118 | 117 | 1 |

## Mapa de taxonomías por tipo de emisor y época

| issuer_type | taxonomy_family | documents | year_from | year_to |
|---|---|---|---|---|
| EN | ipp-enc-2008-01-01 | 615 | 2008 | 2015 |
| EN | ipp_en_2016-06-01 | 74 | 2016 | 2018 |
| EN | ipp_en_2019-01-01 | 160 | 2018 | 2026 |
| GE | ipp-gen-2008-01-01 | 2978 | 2008 | 2017 |
| GE | ipp_ge_2016-06-01 | 695 | 2015 | 2018 |
| GE | ipp_ge_2019-01-01 | 1954 | 2017 | 2026 |
| SE | ipp-seg-2008-01-01 | 45 | 2008 | 2015 |
| SE | ipp_se_2016-06-01 | 10 | 2016 | 2018 |
| SE | ipp_se_2019-01-01 | 42 | 2018 | 2026 |

Detalle por ejercicio en `taxonomy_map.csv`.

## Retraso entre fin de periodo y publicación (días)

n=6574; mín -698, p5 25, mediana 58, p95 119, máx 639. Negativos: 8.

## V2: reexpresiones y versiones

Pares emisor × fin de periodo con más de un `nreg`: 1 (con fechas de publicación distintas: 1). El desplegable del IPP lista una presentación por semestre; si hay más de una, cada `nreg` se conserva con su fecha. Sin duplicados no se puede afirmar que el IPP conserve la versión original tras una reexpresión.

## Cobertura del IBEX histórico (con sesgo de supervivencia no resuelto)

Miembros con pertenencia desde 2008: 65; evaluables (≥ 8 semestres de pertenencia): 48. Umbral `plan_b_min_years_fundamentals` = 4 años = 8 semestres con cifras y fecha real de publicación.

**No alcanzan el umbral: 3 de 48 (6%).** Regla de parada: > 1/3 (ADR 0051).

| company_id | issuers_mapped | member_semesters | covered_semesters | covered_years | assessable | meets_min | first_covered | last_covered |
|---|---|---|---|---|---|---|---|---|
| es_agbar | 1 | 0 | 0 | 0.0 | False | False |  |  |
| es_altadis | 1 | 0 | 0 | 0.0 | False | False |  |  |
| es_antena3 | 1 | 0 | 0 | 0.0 | False | False |  |  |
| es_arcelormittal | 1 | 35 | 0 | 0.0 | True | False |  |  |
| es_cintra | 0 | 3 | 0 | 0.0 | False | False |  |  |
| es_gas_natural | 0 | 37 | 0 | 0.0 | True | False |  |  |
| es_iag | 0 | 31 | 0 | 0.0 | True | False |  |  |
| es_nh_hoteles | 0 | 0 | 0 | 0.0 | False | False |  |  |
| es_sogecable | 0 | 0 | 0 | 0.0 | False | False |  |  |
| es_union_fenosa | 1 | 2 | 2 | 1.0 | False | False | 2008-06-30 | 2008-12-31 |
| es_masmovil | 1 | 3 | 3 | 1.5 | False | False | 2019-06-30 | 2020-06-30 |
| es_almirall | 1 | 4 | 4 | 2.0 | False | False | 2020-06-30 | 2021-12-31 |
| es_ence | 1 | 4 | 4 | 2.0 | False | False | 2018-12-31 | 2020-06-30 |
| es_jazztel | 1 | 4 | 4 | 2.0 | False | False | 2013-06-30 | 2014-12-31 |
| es_pharmamar | 1 | 4 | 4 | 2.0 | False | False | 2020-12-31 | 2022-06-30 |
| es_puig | 1 | 4 | 4 | 2.0 | False | False | 2024-12-31 | 2026-06-30 |
| es_ebro_foods | 1 | 5 | 5 | 2.5 | False | False | 2010-06-30 | 2013-12-31 |
| es_banesto | 1 | 6 | 6 | 3.0 | False | False | 2008-06-30 | 2010-12-31 |
| es_iberia | 1 | 6 | 6 | 3.0 | False | False | 2008-06-30 | 2010-12-31 |
| es_iberdrola_renovables | 1 | 7 | 7 | 3.5 | False | False | 2008-06-30 | 2011-06-30 |
| es_cie_automotive | 1 | 8 | 8 | 4.0 | True | True | 2018-06-30 | 2021-12-31 |
| es_logista | 2 | 8 | 8 | 4.0 | True | True | 2023-03-31 | 2026-09-30 |
| es_unicaja | 1 | 8 | 8 | 4.0 | True | True | 2022-12-31 | 2026-06-30 |
| es_acciona_energia | 1 | 9 | 9 | 4.5 | True | True | 2022-06-30 | 2026-06-30 |
| es_rovi | 1 | 10 | 10 | 5.0 | True | True | 2021-12-31 | 2026-06-30 |
| es_fluidra | 1 | 11 | 11 | 5.5 | True | True | 2021-06-30 | 2026-06-30 |
| es_solaria | 1 | 12 | 12 | 6.0 | True | True | 2020-12-31 | 2026-06-30 |
| es_dia | 1 | 13 | 13 | 6.5 | True | True | 2012-06-30 | 2018-06-30 |
| es_abengoa | 1 | 14 | 14 | 7.0 | True | True | 2008-06-30 | 2015-06-30 |
| es_bme | 1 | 14 | 14 | 7.0 | True | True | 2008-06-30 | 2014-12-31 |
| es_viscofan | 1 | 14 | 14 | 7.0 | True | True | 2013-06-30 | 2021-06-30 |
| es_fcc | 1 | 17 | 15 | 7.5 | True | True | 2008-06-30 | 2016-06-30 |
| es_ohl | 1 | 15 | 15 | 7.5 | True | True | 2008-12-31 | 2015-12-31 |
| es_melia | 1 | 16 | 16 | 8.0 | True | True | 2016-12-31 | 2024-06-30 |
| es_banco_popular | 1 | 18 | 18 | 9.0 | True | True | 2008-06-30 | 2016-12-31 |
| es_bankia | 1 | 18 | 18 | 9.0 | True | True | 2011-12-31 | 2020-12-31 |
| es_colonial | 2 | 19 | 19 | 9.5 | True | True | 2017-06-30 | 2026-06-30 |
| es_abertis | 1 | 20 | 20 | 10.0 | True | True | 2008-06-30 | 2017-12-31 |
| es_cellnex | 1 | 21 | 21 | 10.5 | True | True | 2016-06-30 | 2026-06-30 |
| es_merlin | 1 | 22 | 22 | 11.0 | True | True | 2015-12-31 | 2026-06-30 |
| es_tecnicas_reunidas | 1 | 22 | 22 | 11.0 | True | True | 2008-06-30 | 2018-12-31 |
| es_aena | 1 | 23 | 23 | 11.5 | True | True | 2015-06-30 | 2026-06-30 |
| es_telecinco | 1 | 24 | 24 | 12.0 | True | True | 2008-06-30 | 2019-12-31 |
| es_sacyr | 1 | 25 | 25 | 12.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_gamesa | 1 | 28 | 28 | 14.0 | True | True | 2008-06-30 | 2022-09-30 |
| es_ferrovial | 2 | 37 | 30 | 15.0 | True | True | 2008-06-30 | 2022-12-31 |
| es_amadeus_it | 2 | 31 | 31 | 15.5 | True | True | 2011-06-30 | 2026-06-30 |
| es_acerinox | 1 | 34 | 34 | 17.0 | True | True | 2008-06-30 | 2026-06-30 |
| es_endesa | 1 | 35 | 35 | 17.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_acciona | 1 | 36 | 36 | 18.0 | True | True | 2008-06-30 | 2026-06-30 |
| es_acs | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_banco_sabadell | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_bankinter | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_bbva | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_caixabank | 2 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_enagas | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_grifols | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_iberdrola | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_inditex | 1 | 37 | 37 | 18.5 | True | True | 2008-07-31 | 2026-07-31 |
| es_indra | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_mapfre | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_redeia | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_repsol | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_santander | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |
| es_telefonica | 1 | 37 | 37 | 18.5 | True | True | 2008-06-30 | 2026-06-30 |

Sin emisor asignado: es_cintra, es_gas_natural, es_iag, es_nh_hoteles, es_sogecable.
