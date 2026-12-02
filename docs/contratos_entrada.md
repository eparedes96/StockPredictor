# Contrato de entrada de datos (versión 1)

Generado por `tools/docs/gen_input_contract.py` desde `src/stockpredictor/quality/input_spec.py` (única fuente de verdad); decisión en el ADR 0062. Umbrales en `configs/input_profiles.yaml`.

El sistema **no extrae datos**: recibe un paquete por mercado, lo valida y solo entonces entrena o infiere. La carga manual de CSV o Parquet es el camino principal.

## Perfiles

| Perfil | Habilita | Tablas obligatorias |
|---|---|---|
| P-TECH | modelos técnicos y baselines transversales | index_membership, companies, prices_daily |
| P-FUND | features de fundamentales | index_membership, companies, prices_daily, fundamentals_reported |
| P-VAL | valoraciones (market cap, P/E, P/B…) | index_membership, companies, prices_daily, fundamentals_reported, shares_outstanding, verification_points |

Los perfiles son acumulativos. Hoy nadie cumple P-VAL: las valoraciones siguen apagadas (ADR 0013).

## `index_membership` (obligatoria, desde P-TECH)
Pertenencia al índice con altas y bajas, no solo los constituyentes actuales.

Clave: `company_id, index_id, valid_from`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `company_id` | String | obligatoria | Identidad estable de la empresa, nunca el ticker No admite vacíos. |
| `index_id` | String | obligatoria | Identificador del índice No admite vacíos. |
| `valid_from` | Date | obligatoria | Primer día de pertenencia No admite vacíos. |
| `valid_to` | Date | obligatoria | Último día de pertenencia; vacío si sigue dentro |
| `source` | String | obligatoria | De dónde sale el dato No admite vacíos. |
| `announcement_date` | Date | recomendada | Fecha en que se hizo público el cambio |
| `effective_date` | Date | recomendada | Fecha efectiva del cambio |
| `is_reconstructed` | Boolean | recomendada | Composición reconstruida con posterioridad |
| `confidence` | String | opcional | high, medium o low |
| `is_test_data` | Boolean | obligatoria | Dato de prueba *(la ingesta la completa si falta)* No admite vacíos. |

## `companies` (obligatoria, desde P-TECH)
Maestro de empresas: identidad, mercado, divisa y vida de la cotización.

Clave: `company_id`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `company_id` | String | obligatoria | Identidad estable No admite vacíos. |
| `market_id` | String | obligatoria | Mercado de cotización No admite vacíos. |
| `currency` | String | obligatoria | Divisa de cotización (ISO 4217) No admite vacíos. |
| `isin` | String | recomendada | ISIN |
| `name` | String | recomendada | Nombre |
| `listing_date` | Date | recomendada | Primera sesión cotizada |
| `delisting_date` | Date | recomendada | Última sesión cotizada; vacío si cotiza |
| `delisting_reason` | String | recomendada | merger, bankruptcy, delisted u otro |
| `is_financial` | Boolean | recomendada | Banca o seguros (sus cifras no son comparables); obligatoria si hay fundamentales |
| `sector` | String | opcional | Sector vigente |
| `sector_valid_from` | Date | opcional | Desde cuándo vale el sector |

## `calendar` (recomendada, desde P-TECH)
Sesiones del mercado, para contrastar huecos y barras fuera de sesión.

Clave: `market_id, date`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `market_id` | String | obligatoria | Mercado No admite vacíos. |
| `date` | Date | obligatoria | Fecha No admite vacíos. |
| `is_session` | Boolean | obligatoria | Hubo sesión No admite vacíos. |

## `prices_daily` (obligatoria, desde P-TECH)
Precios diarios: adj_close o close_split_adjusted; close_raw solo si es real.

Clave: `company_id, date`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `company_id` | String | obligatoria | Identidad estable No admite vacíos. |
| `date` | Date | obligatoria | Sesión No admite vacíos. |
| `adj_close` | Float64 | obligatoria | Cierre ajustado (retornos y técnicas); vacío si no hay |
| `close_split_adjusted` | Float64 | obligatoria | Cierre ajustado solo por splits; vacío si no hay |
| `volume` | Int64 | obligatoria | Volumen en títulos |
| `close_raw` | Float64 | recomendada | Cierre real sin ajustar y verificado |
| `close_raw_origin` | String | opcional | observed (la fuente da el cierre real) o reconstructed (cierre ajustado por splits × splits posteriores); obligatoria si hay close_raw en P-VAL |
| `open` | Float64 | recomendada | Apertura |
| `high` | Float64 | recomendada | Máximo |
| `low` | Float64 | recomendada | Mínimo |
| `price_quality` | String | obligatoria | Se deduce de las columnas presentes *(la ingesta la completa si falta)* No admite vacíos. |
| `source` | String | obligatoria | Proveedor o 'manual' *(la ingesta la completa si falta)* No admite vacíos. |
| `snapshot_id` | String | obligatoria | Identificador del paquete *(la ingesta la completa si falta)* No admite vacíos. |
| `is_test_data` | Boolean | obligatoria | Dato de prueba *(la ingesta la completa si falta)* No admite vacíos. |

## `price_adjustment_events` (recomendada, desde P-TECH)
Splits y dividendos con fecha ex; sin ellos no se explican los saltos de precio.

Clave: `company_id, date, event_kind`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `company_id` | String | obligatoria | Identidad estable No admite vacíos. |
| `date` | Date | obligatoria | Fecha ex No admite vacíos. |
| `event_kind` | String | obligatoria | split o dividend No admite vacíos. |
| `ratio` | Float64 | recomendada | Factor del split (nuevas por antigua) |
| `amount` | Float64 | recomendada | Importe del dividendo por acción, en la misma base de splits que close_split_adjusted |

## `fundamentals_reported` (obligatoria, desde P-FUND)
Cifras por empresa, periodo, concepto y versión, con su fecha de publicación.

Clave: `company_id, scope, period_end, concept, version`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `company_id` | String | obligatoria | Identidad estable No admite vacíos. |
| `scope` | String | obligatoria | consolidated o individual No admite vacíos. |
| `period_end` | Date | obligatoria | Cierre del periodo No admite vacíos. |
| `period_type` | String | obligatoria | half_year o year No admite vacíos. |
| `period_start` | Date | recomendada | Primer día del periodo; si falta, se deriva de period_end y period_type |
| `period_start_derived` | Boolean | obligatoria | True si period_start la calculó el sistema *(la ingesta la completa si falta)* No admite vacíos. |
| `concept` | String | obligatoria | Uno de los 11 conceptos canónicos No admite vacíos. |
| `version` | Int64 | obligatoria | 0 = primera versión; 1.. = reexpresiones No admite vacíos. |
| `value` | Float64 | obligatoria | Importe en la divisa; vacío si value_status no es ok |
| `value_status` | String | obligatoria | ok, not_applicable, not_reported o extraction_error No admite vacíos. |
| `currency` | String | obligatoria | Divisa No admite vacíos. |
| `available_at` | Date | obligatoria | Fecha real de publicación de esta versión No admite vacíos. |
| `available_at_estimated` | Boolean | obligatoria | True si la fecha no es la real No admite vacíos. |
| `first_release_value` | Float64 | recomendada | Valor de la primera versión |
| `is_restated` | Boolean | recomendada | La cifra es una reexpresión |
| `is_test_data` | Boolean | obligatoria | Dato de prueba *(la ingesta la completa si falta)* No admite vacíos. |

## `shares_outstanding` (opcional, desde P-VAL)
Acciones emitidas con su fecha de disponibilidad; solo para valoraciones y tamaño (ADR 0065).

Clave: `company_id, available_at`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `company_id` | String | obligatoria | Identidad estable No admite vacíos. |
| `available_at` | Date | obligatoria | Desde cuándo se conoce la cifra No admite vacíos. |
| `shares` | Float64 | obligatoria | Acciones emitidas en la base de splits de as_of_date (no ajustadas a hoy) No admite vacíos. |
| `as_of_date` | Date | recomendada | Fecha a la que se refiere la cifra (p. ej. period_end); ≤ available_at. Si falta se usa available_at |
| `shares_source` | String | recomendada | capital_over_nominal, filing_cover, company_ir, corporate_action o third_party |
| `nominal_value` | Float64 | recomendada | Valor nominal usado (capital ÷ nominal) |
| `capital_value` | Float64 | recomendada | Capital escriturado (capital ÷ nominal) |
| `available_at_estimated` | Boolean | recomendada | True si available_at no es la fecha real de publicación |
| `is_test_data` | Boolean | obligatoria | Dato de prueba *(la ingesta la completa si falta)* No admite vacíos. |

## `index_level` (opcional, desde P-TECH)
Nivel del índice, solo diagnóstico y benchmark (no entra en el modelo).

Clave: `index_id, date, return_type`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `index_id` | String | obligatoria | Índice No admite vacíos. |
| `date` | Date | obligatoria | Fecha No admite vacíos. |
| `level` | Float64 | obligatoria | Nivel No admite vacíos. |
| `return_type` | String | obligatoria | price o total No admite vacíos. |

## `verification_points` (opcional, desde P-TECH)
Datos contrastados con una fuente independiente: cierres reales y fechas de publicación.

Clave: `kind, company_id, date`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `kind` | String | obligatoria | close_raw, available_at, shares o market_cap No admite vacíos. |
| `company_id` | String | obligatoria | Identidad estable No admite vacíos. |
| `date` | Date | obligatoria | Sesión (close_raw) o cierre del periodo (available_at) No admite vacíos. |
| `value` | Float64 | obligatoria | Valor contrastado (cierre real, acciones o capitalización; no en available_at) |
| `date_value` | Date | obligatoria | Fecha de publicación contrastada (solo available_at) |
| `source` | String | obligatoria | Fuente independiente usada No admite vacíos. |
| `source_ref` | String | recomendada | URL o referencia del documento; obligatoria en shares y market_cap |
| `source_independent_of` | String | recomendada | Fuente del paquete de la que el punto es independiente (p. ej. yahoo) |

## `fx` (opcional, desde P-TECH)
Tipos de cambio, solo diagnóstico en EUR (ADR 0012).

Clave: `pair, date`

| Columna | Tipo | Nivel | Descripción |
|---|---|---|---|
| `pair` | String | obligatoria | Par, p. ej. USDEUR No admite vacíos. |
| `date` | Date | obligatoria | Fecha No admite vacíos. |
| `rate` | Float64 | obligatoria | Tasa No admite vacíos. |

## Manifiesto (`manifest.json`)
Campos obligatorios: `contract_version`, `package_id`, `as_of`, `market_id`, `index_id`, `currency`, `calendar_id`, `tables`.
Declaración de procedencia obligatoria: `membership_reconstructed`, `available_at_origin`, `has_verified_close_raw`.

## Reglas de rechazo duro
- Dato real sin `available_at`.
- `available_at` anterior a `period_end` o posterior a `as_of`.
- Fecha inventada sin `is_test_data`.
- Ticker como identidad (se une siempre por `company_id`).

## Si falta la fecha real de publicación
Déjala vacía y declara una estimación conservadora con `available_at_estimated = true`. Nunca la inventes ni la copies de `period_end`.

## Etiquetas que acompañan a cualquier resultado
"con sesgo de supervivencia" (composición o precios de bajas incompletos), "fechas estimadas" (porcentaje) y "sin versiones point-in-time" (sin `first_release_value`).
