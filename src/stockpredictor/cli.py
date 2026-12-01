"""Punto de entrada de terminal. Cada etapa del pipeline es un subcomando (ADR 0015)."""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from stockpredictor import __version__

if TYPE_CHECKING:
    from stockpredictor.validation.gate import Gate

REPO_ROOT = Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stockpredictor",
        description="Predicción de retorno absoluto a N días (investigación cuantitativa).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    ext = sub.add_parser(
        "extract-prices-yahoo",
        help="[LEGADO] "
        "Descarga los precios diarios de Yahoo de las empresas del IBEX 35 a data/raw.",
    )
    ext.add_argument("--snapshot", help="id de la instantánea (por defecto, la fecha UTC de hoy)")
    ext.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    ext.add_argument("--tickers", nargs="+", help="solo estos tickers o company_id")
    ext.add_argument("--limit", type=int, help="solo los N primeros (pruebas)")
    ext.add_argument("--min-interval", type=float, default=2.0, help="segundos entre peticiones")
    ext.add_argument("--max-retries", type=int, default=4)
    ext.add_argument("--dry-run", action="store_true", help="lista lo que se pediría y sale")

    rep = sub.add_parser(
        "report-prices-yahoo",
        help="[LEGADO] Tablas Parquet e informe de cobertura de una instantánea (sin red).",
    )
    rep.add_argument("--snapshot", required=True)
    rep.add_argument("--compare", help="otra instantánea para la regresión de retornos")
    rep.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    rep.add_argument(
        "--as-of", type=dt.date.fromisoformat, help="fecha de la descarga (AAAA-MM-DD)"
    )

    bol = sub.add_parser(
        "extract-prices-bolsamania",
        help="[LEGADO] "
        "Descarga el Close real de Bolsamanía (huecos de Yahoo y comparación) a data/raw.",
    )
    bol.add_argument("--snapshot", help="id de la instantánea (por defecto, la fecha UTC de hoy)")
    bol.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    bol.add_argument(
        "--group",
        choices=["gap_fill", "comparison", "all"],
        default="gap_fill",
        help="gap_fill: empresas sin datos en Yahoo; comparison: empresas con las dos series",
    )
    bol.add_argument("--only", nargs="+", help="solo estos company_id o slugs")
    bol.add_argument("--comparison-end", type=dt.date.fromisoformat, default=dt.date(2014, 12, 31))
    bol.add_argument("--min-interval", type=float, default=2.0, help="segundos entre peticiones")
    bol.add_argument("--max-retries", type=int, default=4)
    bol.add_argument("--dry-run", action="store_true", help="lista los trabajos y sale")

    cnmv = sub.add_parser(
        "extract-fundamentals-cnmv",
        help="[LEGADO] "
        "Descarga las cuentas semestrales del IPP de la CNMV (todos los emisores) a data/raw.",
    )
    cnmv.add_argument("--snapshot", help="id de la instantánea (por defecto, la fecha UTC de hoy)")
    cnmv.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    cnmv.add_argument("--only", nargs="+", help="subcadenas de código, CIF o nombre del emisor")
    cnmv.add_argument("--max-issuers", type=int, help="limita el número de emisores (pruebas)")
    cnmv.add_argument("--min-interval", type=float, default=1.5, help="segundos entre peticiones")
    cnmv.add_argument("--max-retries", type=int, default=4)

    crep = sub.add_parser(
        "report-fundamentals-cnmv",
        help="[LEGADO] "
        "Tabla de documentos, mapa de taxonomías e informe de cobertura del IPP (sin red).",
    )
    crep.add_argument("--snapshot", required=True)
    crep.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    crep.add_argument("--out-dir", type=Path, help="por defecto, <instantánea>/report")

    brep = sub.add_parser(
        "report-prices-bolsamania",
        help="[LEGADO] Tabla Parquet, cobertura y diagnóstico del cociente real/Yahoo (sin red).",
    )
    brep.add_argument("--snapshot", required=True)
    brep.add_argument("--yahoo-snapshot", required=True, help="instantánea de Yahoo a comparar")
    brep.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    brep.add_argument("--yahoo-raw-dir", type=Path, help="raw de Yahoo si es otro directorio")
    brep.add_argument("--as-of", type=dt.date.fromisoformat, help="fecha de la descarga")
    brep.add_argument("--comparison-end", type=dt.date.fromisoformat, default=dt.date(2014, 12, 31))

    p10 = sub.add_parser(
        "report-p1-0",
        help="Informe P1-0: N_eff, error típico del RankIC, MDE y permutación solo con precios.",
    )
    p10.add_argument("--snapshot", required=True, help="instantánea de Yahoo con tablas Parquet")
    p10.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    p10.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "p1_0")
    p10.add_argument("--permutations", type=int, default=1000)
    p10.add_argument("--seed", type=int, default=20261126)
    mh2 = sub.add_parser(
        "report-mh2",
        help="MH-2: N_eff, MDE y viabilidad a h30, h90, h182 y h365 con el código de P1-0.",
    )
    mh2.add_argument("--snapshot", required=True)
    mh2.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    mh2.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "mh2")
    mh2.add_argument("--baseline-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "p1_0")
    mh2.add_argument("--permutations", type=int, default=1000)
    mh2.add_argument("--seed", type=int, default=20261126)
    mh3 = sub.add_parser(
        "report-mh3",
        help="MH-3: costes, rotación y break-even por horizonte (baselines, tercil alto).",
    )
    mh3.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    mh3.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "mh3")
    exc = sub.add_parser(
        "extract-prices-continuo",
        help="[LEGADO] "
        "Descarga de Yahoo los precios de los nombres del Mercado Continuo que no están en "
        "el historial del IBEX (data/reference/continuo_tickers.csv) y construye las tablas.",
    )
    exc.add_argument("--snapshot", required=True)
    exc.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    exc.add_argument("--min-interval", type=float, default=2.0)
    exc.add_argument("--max-retries", type=int, default=4)
    exc.add_argument(
        "--ticker-source",
        action="append",
        help="solo filas con este ticker_source (repetible); por defecto todas",
    )
    bcu = sub.add_parser(
        "build-continuo-universe",
        help="[LEGADO] Universo elegible del Continuo por liquidez point-in-time (CO-1, ADR 0053).",
    )
    bcu.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    bcu.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "universe" / "continuo")
    bcu.add_argument("--report-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "co1")
    rc = sub.add_parser(
        "report-continuo",
        help="[LEGADO] "
        "Informe de ganancia de potencia al ampliar el IBEX al Mercado Continuo (ADR 0036).",
    )
    rc.add_argument("--ibex-snapshot", required=True)
    rc.add_argument("--continuo-snapshot", required=True)
    rc.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    rc.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "continuo")
    rc.add_argument("--permutations", type=int, default=1000)
    rc.add_argument("--seed", type=int, default=20261126)
    bip = sub.add_parser(
        "build-interim-prices",
        help="[LEGADO] "
        "Une Yahoo y Bolsamanía en data/interim/prices/<hash>/ con contrato validado (CV-1).",
    )
    bip.add_argument(
        "--yahoo-snapshot", action="append", required=True, help="repetible; la última manda"
    )
    bip.add_argument("--bolsamania-snapshot", help="instantánea de Bolsamanía (opcional)")
    bip.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    bip.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "interim" / "prices")
    bip.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    bif = sub.add_parser(
        "build-interim-fundamentals",
        help="[LEGADO] Lee el raw del IPP de la CNMV a data/interim/fundamentals/<hash>/ (FS-2).",
    )
    bif.add_argument("--snapshot", required=True, help="instantánea de raw/fundamentals/cnmv")
    bif.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    bif.add_argument(
        "--out-dir", type=Path, default=REPO_ROOT / "data" / "interim" / "fundamentals"
    )
    bif.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    bif.add_argument("--workers", type=int, help="procesos (por defecto, hasta 4)")
    fc = sub.add_parser(
        "report-features-coverage",
        help="Informe de cobertura de las features técnicas sobre el interim de precios (CV-3).",
    )
    fc.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    fc.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "cv3")
    fa = sub.add_parser(
        "report-fundamentals-alignment",
        help="Cobertura de la alineación point-in-time de fundamentales sobre el IBEX (FS-3).",
    )
    fa.add_argument("--fundamentals-dir", type=Path, required=True)
    fa.add_argument("--prices-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    fa.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "fs3")
    ffr = sub.add_parser(
        "report-fundamentals-features",
        help="Cobertura, colinealidad y VIF de las features de fundamentales (FS-4).",
    )
    ffr.add_argument("--fundamentals-dir", type=Path, required=True)
    ffr.add_argument("--prices-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    ffr.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "fs4")
    bd = sub.add_parser(
        "build-dataset",
        help="Ensambla el dataset (empresa, fecha de decisión) de un horizonte (CV-5).",
    )
    bd.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    bd.add_argument(
        "--horizon", type=int, required=True, help="N en días naturales (ver configs/horizons.yaml)"
    )
    bd.add_argument(
        "--frequency", choices=["weekly", "monthly"], help="por defecto, horizons.yaml (ADR 0026)"
    )
    bd.add_argument(
        "--fundamentals-dir",
        type=Path,
        help="data/interim/fundamentals/<hash>: añade al dataset la tabla ampliada de "
        "fundamentales (rango por fecha, estados; FS-6, ADR 0058). No cambia dataset_hash.",
    )
    bd.add_argument(
        "--valuation-dir",
        type=Path,
        help="data/interim/valuation/<hash>: añade al dataset la tabla de valoraciones (market "
        "cap, P/B, P/S, P/E y dividend yield; rango por fecha y estados; ADR 0065). Exige "
        "--fundamentals-dir y un veredicto P-VAL. No cambia dataset_hash.",
    )
    bd.add_argument(
        "--verdict",
        type=Path,
        help="verdict.json de `validate-input --out` (uso train); junto a él debe estar el paquete "
        "validado, o indícalo con --package (ADR 0062)",
    )
    bd.add_argument("--package", type=Path, help="directorio del paquete validado")
    bd.add_argument(
        "--legacy-no-gate",
        action="store_true",
        help="sin veredicto: datos anteriores al contrato de entrada; queda anotado en el run",
    )
    bd.add_argument(
        "--universe",
        help="por defecto, el índice del interim importado de un paquete o, si no, ibex35",
    )
    bd.add_argument(
        "--eligible",
        type=Path,
        default=REPO_ROOT / "data" / "universe" / "continuo" / "eligible.parquet",
        help="solo con --universe continuo: eligible.parquet de build-continuo-universe (ADR 0053)",
    )
    bd.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "datasets")
    bd.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    te = sub.add_parser(
        "train-eval",
        help="Ridge walk-forward y baselines de un horizonte, con registro de run (CV-8).",
    )
    te.add_argument(
        "--horizon", type=int, required=True, help="N en días naturales (ver configs/horizons.yaml)"
    )
    te.add_argument("--dataset-dir", type=Path, help="data/datasets/<universo>/h<N>/<hash>")
    te.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    te.add_argument(
        "--legacy-no-gate",
        action="store_true",
        help="acepta un dataset sin veredicto de entrada (anterior a la compuerta de ADR 0062)",
    )
    te.add_argument(
        "--ablation", choices=["robust_z", "no_close_only"], help="ablación pre-registrada"
    )
    te.add_argument(
        "--candidate",
        choices=["ridge_rank_8f", "lightgbm_fixed_smoke"],
        default="ridge_rank_8f",
        help="lightgbm_fixed_smoke: prueba de interfaz de CV-9 (hiperparámetros fijos)",
    )
    te.add_argument("--universe", default="ibex35")
    te.add_argument("--permutations", type=int, default=1000)
    te.add_argument("--bootstrap", type=int, default=2000)
    te.add_argument("--no-register", action="store_true", help="no registra challenger")
    te.add_argument("--experiments-dir", type=Path, default=REPO_ROOT / "experiments")
    te.add_argument("--models-dir", type=Path, default=REPO_ROOT / "models")
    te.add_argument("--datasets-dir", type=Path, default=REPO_ROOT / "data" / "datasets")
    ab = sub.add_parser(
        "ablation-fundamentals",
        help="Ablación pre-registrada de FS-5: precio, fundamentales y ambos frente a baja "
        "volatilidad 60, con Holm y costes (ADR 0051). Gasta hashes del presupuesto.",
    )
    ab.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    ab.add_argument("--horizons", type=int, nargs="+", help="por defecto, los confirmatorios")
    ab.add_argument("--universe", default="ibex35")
    ab.add_argument("--permutations", type=int, default=1000)
    ab.add_argument("--bootstrap", type=int, default=2000)
    ab.add_argument("--experiments-dir", type=Path, default=REPO_ROOT / "experiments")
    ab.add_argument("--datasets-dir", type=Path, default=REPO_ROOT / "data" / "datasets")
    ab.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "fs5")
    ab.add_argument(
        "--legacy-no-gate",
        action="store_true",
        help="acepta un dataset de fundamentales sin veredicto (datos anteriores al contrato)",
    )
    hc = sub.add_parser(
        "report-horizon-curve",
        help="MH-4: ridge_price y baselines en h30, h90, h182 y h365 con corrección por familia "
        "(máx-t conjunto, Holm). Solo gasta hashes exploratorios; con --dry-run no entrena.",
    )
    hc.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    hc.add_argument("--horizons", type=int, nargs="+", help="por defecto, los modelables")
    hc.add_argument("--universe", default="ibex35")
    hc.add_argument("--permutations", type=int, default=1000)
    hc.add_argument("--bootstrap", type=int, default=2000)
    hc.add_argument("--dry-run", action="store_true", help="solo cuenta hashes nuevos")
    hc.add_argument("--experiments-dir", type=Path, default=REPO_ROOT / "experiments")
    hc.add_argument("--datasets-dir", type=Path, default=REPO_ROOT / "data" / "datasets")
    hc.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "mh4")
    co2 = sub.add_parser(
        "report-continuo-curve",
        help="CO-2: ridge_price y baselines en el Continuo líquido (h30, h90, h182, h365), con "
        "la misma corrección por familia que MH-4. Gasta hashes entre universos; --dry-run "
        "no entrena.",
    )
    co2.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    co2.add_argument("--horizons", type=int, nargs="+", help="por defecto, los modelables")
    co2.add_argument("--universe", default="continuo")
    co2.add_argument("--permutations", type=int, default=1000)
    co2.add_argument("--bootstrap", type=int, default=2000)
    co2.add_argument("--dry-run", action="store_true", help="solo cuenta hashes nuevos")
    co2.add_argument("--experiments-dir", type=Path, default=REPO_ROOT / "experiments")
    co2.add_argument("--datasets-dir", type=Path, default=REPO_ROOT / "data" / "datasets")
    co2.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "co2")
    bk = sub.add_parser(
        "backtest",
        help="Backtest con costes y liquidez sobre un run de CV-8 (CV-10, ADR 0047).",
    )
    bk.add_argument(
        "--cv8-run-dir",
        type=Path,
        required=True,
        help="experiments/cv8_*/ (con predictions.parquet)",
    )
    bk.add_argument("--dataset-dir", type=Path, required=True)
    bk.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    bk.add_argument("--universe", default="ibex35")
    bk.add_argument("--bootstrap", type=int, default=2000)
    bk.add_argument("--experiments-dir", type=Path, default=REPO_ROOT / "experiments")
    rv = sub.add_parser(
        "report-vertical-cut",
        help="Informe del corte vertical (CV-11): diagnósticos sobre los runs ya hechos.",
    )
    rv.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    rv.add_argument("--universe", default="ibex35")
    rv.add_argument(
        "--horizons", type=int, nargs="+", help="por defecto, los confirmatorios de horizons.yaml"
    )
    rv.add_argument("--experiments-dir", type=Path, default=REPO_ROOT / "experiments")
    rv.add_argument("--datasets-dir", type=Path, default=REPO_ROOT / "data" / "datasets")
    rv.add_argument("--archive-dir", type=Path, default=REPO_ROOT / "data" / "predictions")
    rv.add_argument(
        "--out-dir", type=Path, default=REPO_ROOT / "docs" / "informes" / "corte_vertical"
    )
    rv.add_argument("--bootstrap", type=int, default=2000)
    rp = sub.add_parser(
        "refresh-prices",
        help="[LEGADO] "
        "Instantánea nueva de Yahoo (tickers del IBEX) + interim de precios para el archivo "
        "de predicciones (CV-4). 429 = parada, salida 2 y sin interim.",
    )
    rp.add_argument("--snapshot", help="id de la instantánea (por defecto, la fecha UTC de hoy)")
    rp.add_argument(
        "--base-snapshot",
        action="append",
        default=[],
        help="instantánea(s) anteriores de Yahoo con las empresas que ya no se descargan; "
        "repetible; la nueva manda",
    )
    rp.add_argument("--bolsamania-snapshot", help="instantánea de Bolsamanía (opcional)")
    rp.add_argument("--raw-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    rp.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "interim" / "prices")
    rp.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    rp.add_argument("--min-interval", type=float, help="segundos entre peticiones (configs)")
    rp.add_argument("--max-retries", type=int, default=4)
    pb = sub.add_parser(
        "predict-baselines",
        help="Archiva las predicciones de los baselines (momentum 12-1, reversión 1m, baja "
        "volatilidad 60 y componente de mercado) para la sesión <= as-of (CV-4).",
    )
    pb.add_argument(
        "--as-of", type=dt.date.fromisoformat, help="AAAA-MM-DD (por defecto, hoy en Madrid)"
    )
    pb.add_argument("--interim-dir", type=Path, help="data/interim/prices/<hash> (def.: el último)")
    pb.add_argument(
        "--verdict",
        type=Path,
        help="verdict.json de `validate-input --out` (uso infer); junto a él debe estar el paquete "
        "validado, o indícalo con --package (ADR 0062)",
    )
    pb.add_argument("--package", type=Path, help="directorio del paquete validado")
    pb.add_argument(
        "--legacy-no-gate",
        action="store_true",
        help="sin veredicto: datos anteriores al contrato de entrada; queda anotado en el run",
    )
    pb.add_argument("--archive-dir", type=Path, default=REPO_ROOT / "data" / "predictions")
    pb.add_argument("--models-dir", type=Path, default=REPO_ROOT / "models")
    pb.add_argument("--runs-dir", type=Path, default=REPO_ROOT / "runs")
    pb.add_argument("--interim-root", type=Path, default=REPO_ROOT / "data" / "interim" / "prices")
    it = sub.add_parser(
        "init-input-template",
        help="Crea la plantilla de un paquete de entrada (CSV vacíos, manifiesto y guía).",
    )
    it.add_argument("--profile", choices=["P-TECH", "P-FUND", "P-VAL"], default="P-TECH")
    it.add_argument("--out", type=Path, required=True)
    it.add_argument("--with-optional", action="store_true", help="incluye las tablas opcionales")

    el = sub.add_parser(
        "export-legacy-package",
        help="Convierte un interim de precios y la composición de data/reference en un paquete "
        "del contrato (para validarlo y pasar la compuerta; ADR 0062, VI-6).",
    )
    el.add_argument("--interim-dir", type=Path, required=True, help="data/interim/prices/<hash>")
    el.add_argument("--out", type=Path, required=True)
    el.add_argument("--index", default="ibex35")
    el.add_argument("--profile", choices=["P-TECH", "P-FUND", "P-VAL"], default="P-TECH")
    el.add_argument(
        "--fundamentals-dir",
        type=Path,
        default=None,
        help="data/interim/fundamentals/<hash>: añade fundamentals_reported e is_financial "
        "(perfil P-FUND; ADR 0064)",
    )

    ip_ = sub.add_parser(
        "import-package",
        help="Convierte un paquete de entrada ingerido en interim de precios y membresía, "
        "para build-dataset y train-eval sin extractores (ADR 0063).",
    )
    ip_.add_argument("--package", type=Path, required=True, help="salida de ingest-input")
    ip_.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "data" / "interim" / "prices",
        help="raíz de interim",
    )
    ip_.add_argument(
        "--valuation-out",
        type=Path,
        default=REPO_ROOT / "data" / "interim" / "valuation",
        help="raíz del interim de valoraciones (solo si el paquete trae shares_outstanding)",
    )
    ip_.add_argument(
        "--reconstruct-close-raw",
        action="store_true",
        help="reconstruye close_raw donde falta (close_split_adjusted × splits posteriores) y lo "
        "marca `reconstructed` (ADR 0065)",
    )
    ip_.add_argument(
        "--fundamentals-out",
        type=Path,
        default=REPO_ROOT / "data" / "interim" / "fundamentals",
        help="raíz del interim de fundamentales (solo si el paquete trae fundamentals_reported)",
    )

    ii = sub.add_parser(
        "ingest-input",
        help="Convierte un paquete de entrada (CSV o Parquet) en Parquet tipado, con manifiesto.",
    )
    ii.add_argument("--input", type=Path, required=True)
    ii.add_argument("--out", type=Path, required=True)
    ii.add_argument("--profile", choices=["P-TECH", "P-FUND", "P-VAL"], default="P-TECH")
    ii.add_argument("--delimiter", default=",", help="separador de los CSV (por defecto coma)")

    vi = sub.add_parser(
        "validate-input",
        help="Valida un paquete de entrada ya ingerido (solo lee Parquet; sin red).",
    )
    vi.add_argument("--package", type=Path, required=True, help="salida de ingest-input")
    vi.add_argument("--profile", choices=["P-TECH", "P-FUND", "P-VAL"], default=None)
    vi.add_argument("--use", choices=["train", "infer"], default="train")
    vi.add_argument(
        "--reference-date", type=dt.date.fromisoformat, help="hoy (AAAA-MM-DD), para inferir"
    )
    vi.add_argument("--no-probe", action="store_true", help="omite la sonda de fuga (más rápido)")
    vi.add_argument("--out", type=Path, help="carpeta donde escribir verdict.json y el informe")

    ds_ = sub.add_parser(
        "derive-shares",
        help="Deriva shares_outstanding = capital escriturado ÷ valor nominal vigente "
        "(ADR 0065) y lo escribe con el formato del contrato de entrada.",
    )
    ds_.add_argument("--capital", type=Path, required=True, help="CSV o Parquet del capital")
    ds_.add_argument("--nominal", type=Path, required=True, help="CSV o Parquet del nominal")
    ds_.add_argument("--out", type=Path, required=True, help="carpeta de salida")
    ds_.add_argument("--format", choices=["csv", "parquet"], default="csv")

    vc = sub.add_parser(
        "verify-closes",
        help="Genera la muestra estratificada de cierres reales a contrastar con una fuente "
        "independiente y calcula la tasa de aciertos de los puntos ya contrastados (ADR 0065).",
    )
    vc.add_argument("--package", type=Path, required=True, help="salida de ingest-input")
    vc.add_argument("--out", type=Path, required=True, help="carpeta de salida")
    vc.add_argument(
        "--points",
        type=Path,
        default=None,
        help="CSV o Parquet con los puntos ya contrastados (kind, company_id, date, value, "
        "source, source_ref, source_independent_of); sin él se genera la muestra",
    )
    vc.add_argument(
        "--n", type=int, default=None, help="tamaño de la muestra (por defecto, el mínimo)"
    )
    vc.add_argument("--seed", type=int, default=0)

    return parser


def _setup_logging(logfile: Path | None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if logfile:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(logfile, encoding="utf8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
        force=True,
    )


def session_may_be_open(now: dt.datetime | None = None) -> bool:
    """¿Está (o puede estar) abierta la sesión de Madrid? Lunes a viernes, 08:55 a 17:40 locales."""
    from zoneinfo import ZoneInfo

    local = (now or dt.datetime.now(dt.UTC)).astimezone(ZoneInfo("Europe/Madrid"))
    minutes = local.hour * 60 + local.minute
    return local.weekday() < 5 and 8 * 60 + 55 <= minutes <= 17 * 60 + 40


def _cmd_extract(args: argparse.Namespace) -> int:
    from stockpredictor.extraction import yahoo, yahoo_tickers

    snapshot = args.snapshot or dt.datetime.now(dt.UTC).date().isoformat()
    sdir = yahoo.snapshot_dir(args.raw_dir, snapshot)
    _setup_logging(None if args.dry_run else sdir / "run.log")
    table = yahoo_tickers.load_ticker_table()
    windows = yahoo_tickers.membership_windows()
    targets, no_ticker = yahoo_tickers.select_targets(
        table, windows, set(args.tickers) if args.tickers else None
    )
    if args.limit:
        targets = targets[: args.limit]
    log = logging.getLogger("stockpredictor.cli")
    if session_may_be_open():
        log.warning(
            "La Bolsa de Madrid puede estar abierta: Yahoo entrega la barra del día en curso "
            "sin cerrar. Mejor lanzar después de las 18:00 (hora de Madrid)."
        )
    log.info(
        "instantánea %s: %d tickers (%d empresas sin ticker conocido) -> %s",
        snapshot, len(targets), no_ticker.height, sdir,
    )  # fmt: skip
    if args.dry_run:
        for t in targets:
            print(f"{t.ticker}\t{t.company_id}")
        return 0
    client = yahoo.YahooClient(
        settings=yahoo.YahooSettings(min_interval=args.min_interval, max_retries=args.max_retries)
    )
    try:
        summary = yahoo.download_snapshot(targets, args.raw_dir, snapshot, client)
    except yahoo.RunAborted as exc:
        log.error("%s", exc)
        return 2
    log.info(
        "terminado: %d pedidos, %d en caché, %d ok, %d 404, %d fallos",
        summary.requested, summary.cached, summary.ok, summary.not_found, summary.failed,
    )  # fmt: skip
    return 0 if summary.failed == 0 else 1


def _cmd_report(args: argparse.Namespace) -> int:
    from stockpredictor.extraction import yahoo, yahoo_report, yahoo_tables, yahoo_tickers

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    info = yahoo_tables.build_tables(args.raw_dir, args.snapshot)
    log.info("tablas: %s", info)
    as_of = args.as_of or dt.date.today()
    table = yahoo_tickers.load_ticker_table()
    windows = yahoo_tickers.membership_windows(today=as_of)
    cov, no_ticker, summary = yahoo_report.coverage(
        args.raw_dir, args.snapshot, table, windows, as_of=as_of
    )
    compare = None
    if args.compare:
        yahoo_tables.build_tables(args.raw_dir, args.compare)
        per, csum = yahoo_report.compare_snapshots(args.raw_dir, args.compare, args.snapshot)
        compare = (args.compare, per, csum)
        per.write_csv(yahoo.snapshot_dir(args.raw_dir, args.snapshot) / "regression.csv")
    sdir = yahoo.snapshot_dir(args.raw_dir, args.snapshot)
    cov.write_csv(sdir / "coverage.csv")
    import polars as pl

    prices = pl.read_parquet(sdir / yahoo_tables.PRICES_FILE)
    by_year = yahoo_report.member_coverage_by_year(prices, last_year=as_of.year)
    by_year.write_csv(sdir / "member_coverage_by_year.csv")
    md = yahoo_report.render_markdown(args.snapshot, cov, no_ticker, summary, compare, by_year)
    (sdir / "coverage_report.md").write_text(md, encoding="utf8")
    print(md)
    return 0


def _cmd_extract_bolsamania(args: argparse.Namespace) -> int:
    from stockpredictor.extraction import bolsamania as bm
    from stockpredictor.extraction import bolsamania_slugs as bs
    from stockpredictor.extraction import yahoo_tickers

    snapshot = args.snapshot or dt.datetime.now(dt.UTC).date().isoformat()
    sdir = bm.snapshot_dir(args.raw_dir, snapshot)
    _setup_logging(None if args.dry_run else sdir / "run.log")
    log = logging.getLogger("stockpredictor.cli")
    as_of = dt.datetime.now(dt.UTC).date()
    purposes = {"gap_fill", "comparison"} if args.group == "all" else {args.group}
    jobs, skipped = bs.select_jobs(
        bs.load_slug_table(),
        yahoo_tickers.membership_windows(today=as_of),
        purposes=purposes,
        as_of=as_of,
        comparison_end=args.comparison_end,
        only=set(args.only) if args.only else None,
    )
    log.info(
        "instantánea %s: %d trabajos, %d omitidos -> %s", snapshot, len(jobs), len(skipped), sdir
    )
    for cid, why in skipped:
        log.info("omitida %s: %s", cid, why)
    if args.dry_run:
        for j in jobs:
            print(f"{j.company_id}\t{j.slug}\t{j.start}\t{j.end}\t{j.purpose}")
        return 0
    client = bm.BolsamaniaClient(
        settings=bm.BolsamaniaSettings(min_interval=args.min_interval, max_retries=args.max_retries)
    )
    try:
        summary = bm.download_snapshot(jobs, args.raw_dir, snapshot, client)
    except bm.RunAborted as exc:
        log.error("%s", exc)
        return 2
    log.info(
        "terminado: %d pedidos, %d en caché, %d ok, %d vacíos, %d partidos, %d slug inexistente, "
        "%d sin históricos, %d fallos",
        summary.requested, summary.cached, summary.ok, summary.empty, summary.split,
        summary.slug_not_found, summary.no_history, summary.failed,
    )  # fmt: skip
    return 0 if summary.failed == 0 else 1


def _cmd_extract_cnmv(args: argparse.Namespace) -> int:
    from stockpredictor.extraction import cnmv_ipp as ci

    snapshot = args.snapshot or dt.datetime.now(dt.UTC).date().isoformat()
    sdir = ci.snapshot_dir(args.raw_dir, snapshot)
    _setup_logging(sdir / "run.log")
    log = logging.getLogger("stockpredictor.cli")
    client = ci.IppClient(
        settings=ci.IppSettings(min_interval=args.min_interval, max_retries=args.max_retries)
    )
    try:
        s = ci.download_snapshot(
            args.raw_dir, snapshot, client, only=args.only, max_issuers=args.max_issuers
        )
    except ci.RunAborted as exc:
        log.error("%s", exc)
        return 2
    log.info(
        "terminado: %d/%d emisores, %d periodos listados, %d pedidos, %d en caché, %d xbrl ok, "
        "%d sin detalle, %d sin xbrl, %d fallos",
        s.issuers_done, s.issuers_total, s.periods_listed, s.requested, s.cached, s.ok,
        s.no_detail, s.no_xbrl, s.failed,
    )  # fmt: skip
    return 0 if s.failed == 0 else 1


def _cmd_report_cnmv(args: argparse.Namespace) -> int:
    from stockpredictor.extraction import cnmv_ipp as ci
    from stockpredictor.extraction import cnmv_ipp_report as cr

    sdir = ci.snapshot_dir(args.raw_dir, args.snapshot)
    out = cr.build_report(sdir, args.out_dir or sdir / "report")
    print(out)
    return 0


def _cmd_report_bolsamania(args: argparse.Namespace) -> int:
    import polars as pl

    from stockpredictor.extraction import bolsamania as bm
    from stockpredictor.extraction import bolsamania_report as br
    from stockpredictor.extraction import bolsamania_slugs as bs
    from stockpredictor.extraction import yahoo, yahoo_tickers
    from stockpredictor.extraction.bolsamania_tables import build_tables

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    info = build_tables(args.raw_dir, args.snapshot)
    log.info("tablas: %s", info)
    as_of = args.as_of or dt.date.today()
    sdir = bm.snapshot_dir(args.raw_dir, args.snapshot)
    bolsa = br.load_prices(sdir)
    ydir = yahoo.snapshot_dir(args.yahoo_raw_dir or args.raw_dir, args.yahoo_snapshot)
    yprices = pl.read_parquet(ydir / "prices.parquet")
    windows = yahoo_tickers.membership_windows(today=as_of)
    slugs = bs.load_slug_table()
    jobs = slugs.select("company_id", pl.col("bolsamania_slug").alias("slug"), "purpose")
    jobs = jobs.filter(pl.col("company_id").is_in(windows["company_id"].to_list()))
    cov = br.coverage(bolsa, windows, sdir, jobs, as_of=as_of)
    gap = bolsa.filter(
        pl.col("company_id").is_in(slugs.filter(pl.col("purpose") == "gap_fill")["company_id"])
    )
    by_year = br.coverage_by_year_before_after(yprices, gap, last_year=as_of.year)
    yevents = pl.read_parquet(ydir / "events.parquet").filter(pl.col("event_type") == "split")
    summary, steps = br.ratio_diagnostic(
        bolsa.filter(pl.col("date") <= args.comparison_end), yprices, yevents
    )
    cov.write_csv(sdir / "coverage.csv")
    by_year.write_csv(sdir / "member_coverage_by_year.csv")
    summary.write_csv(sdir / "ratio_summary.csv")
    steps.write_csv(sdir / "ratio_steps.csv")
    md = br.render_markdown(args.snapshot, cov, by_year, (summary, steps, args.yahoo_snapshot))
    (sdir / "coverage_report.md").write_text(md, encoding="utf8")
    print(md)
    return 0


def _cmd_report_p1_0(args: argparse.Namespace) -> int:
    from stockpredictor.evaluation import p1_0
    from stockpredictor.universe import membership

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    prices, sha = p1_0.load_prices_verified(args.raw_dir, args.snapshot)
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    params = p1_0.Params.from_configs(n_perm=args.permutations, seed=args.seed)
    meta = {"snapshot_id": args.snapshot, "prices_sha256": sha}
    res = p1_0.run(prices, intervals, membership.prices_from(), params, meta)
    p1_0.write_outputs(res, args.out_dir)
    log.info("informe en %s", args.out_dir / "informe.md")
    print(res.summary)
    return 0


def _cmd_report_mh2(args: argparse.Namespace) -> int:
    import polars as pl

    from stockpredictor.evaluation import mh2, p1_0
    from stockpredictor.universe import membership

    _setup_logging(None)
    prices, sha = p1_0.load_prices_verified(args.raw_dir, args.snapshot)
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    params = mh2.params(args.permutations, args.seed)
    meta = {"snapshot_id": args.snapshot, "prices_sha256": sha}
    res = p1_0.run(prices, intervals, membership.prices_from(), params, meta)
    p1_0.write_outputs(res, args.out_dir)
    rep = mh2.reproduction(res, args.baseline_dir)
    rep.write_csv(args.out_dir / "reproduction.csv")
    print(res.summary)
    print(rep.filter(~pl.col("ok")) if rep.height else rep)
    print(f"reproduccion h90/h365: {int(rep['ok'].sum())}/{rep.height} filas ok")
    return 0 if bool(rep["ok"].all()) else 1


def _cmd_report_mh3(args: argparse.Namespace) -> int:
    from stockpredictor.evaluation import mh3_run

    _setup_logging(None)
    out = mh3_run.run_mh3(args.interim_dir, args.out_dir)
    print((out / "informe.md").read_text(encoding="utf8"))
    return 0


def _cmd_extract_continuo(args: argparse.Namespace) -> int:
    import polars as pl

    from stockpredictor.extraction import yahoo, yahoo_tables

    sdir = yahoo.snapshot_dir(args.raw_dir, args.snapshot)
    _setup_logging(sdir / "run.log")
    table = pl.read_csv(REPO_ROOT / "data" / "reference" / "continuo_tickers.csv").filter(
        ~pl.col("in_ibex_history")
    )
    if args.ticker_source:
        table = table.filter(pl.col("ticker_source").is_in(args.ticker_source))
    targets = [
        yahoo.Target(ticker=t, company_id=c)
        for t, c in zip(table["yahoo_ticker"], table["company_id"], strict=True)
    ]
    client = yahoo.YahooClient(
        settings=yahoo.YahooSettings(min_interval=args.min_interval, max_retries=args.max_retries)
    )
    try:
        summary = yahoo.download_snapshot(targets, args.raw_dir, args.snapshot, client)
    except yahoo.RunAborted as exc:
        logging.getLogger("stockpredictor.cli").error("%s", exc)
        return 2
    yahoo_tables.build_tables(args.raw_dir, args.snapshot)
    print(summary)
    return 0 if summary.failed == 0 else 1


def _cmd_build_continuo_universe(args: argparse.Namespace) -> int:
    from stockpredictor.universe import continuo_build

    _setup_logging(None)
    summary = continuo_build.build(args.interim_dir, args.out_dir)
    path = continuo_build.write_report(summary, args.report_dir)
    print(path.read_text(encoding="utf8"))
    return 0


def _cmd_report_continuo(args: argparse.Namespace) -> int:
    from stockpredictor.evaluation import continuo, p1_0
    from stockpredictor.universe import membership

    _setup_logging(None)
    prices, shas = continuo.load_combined_prices(
        args.raw_dir, [args.ibex_snapshot, args.continuo_snapshot]
    )
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    params = p1_0.Params.from_configs(n_perm=args.permutations, seed=args.seed)
    meta: dict[str, Any] = {
        "snapshots": shas,
        "prices_from": membership.prices_from().isoformat(),
        "data_end": str(prices["date"].max()),
        "commit": p1_0._git_commit(),
    }
    results = continuo.run_scenarios(prices, intervals, membership.prices_from(), params, meta)
    continuo.write(results, meta, args.out_dir)
    return 0


def _cmd_build_interim_prices(args: argparse.Namespace) -> int:
    import json
    import shutil

    from stockpredictor.interim import prices as ip

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    out = ip.build_interim_prices(
        args.raw_dir, args.out_dir, args.yahoo_snapshot, args.bolsamania_snapshot
    )
    run_dir = args.runs_dir / f"{dt.datetime.now(dt.UTC):%Y-%m-%d}_cv1_{out.name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(out / ip.MANIFEST_FILE, run_dir / "run.json")
    shutil.copy(out / "quality_report.md", run_dir / "quality_report.md")
    log.info("interim en %s; resumen en %s", out, run_dir)
    print(json.loads((out / ip.MANIFEST_FILE).read_text(encoding="utf8"))["summary"])
    return 0


def _cmd_build_interim_fundamentals(args: argparse.Namespace) -> int:
    import json
    import shutil

    from stockpredictor.interim import fundamentals as fu

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    out = fu.build_interim_fundamentals(
        args.raw_dir, args.out_dir, args.snapshot, workers=args.workers
    )
    run_dir = args.runs_dir / f"{dt.datetime.now(dt.UTC):%Y-%m-%d}_fs2_{out.name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(out / fu.MANIFEST_FILE, run_dir / "run.json")
    shutil.copy(out / fu.REPORT_FILE, run_dir / fu.REPORT_FILE)
    log.info("interim en %s; resumen en %s", out, run_dir)
    print(json.loads((out / fu.MANIFEST_FILE).read_text(encoding="utf8"))["summary"]["rows"])
    return 0


def _cmd_report_features_coverage(args: argparse.Namespace) -> int:
    import json

    import polars as pl

    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.evaluation import features_coverage as fcov
    from stockpredictor.interim import prices as ip
    from stockpredictor.universe import membership

    _setup_logging(None)
    manifest = json.loads((args.interim_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    prices = pl.read_parquet(args.interim_dir / ip.PRICES_FILE)
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    hz = horizons_cfg.load(REPO_ROOT / "configs")
    freq = {h: hz.sampling[h] for h in hz.modelable}
    meta = {
        "interim_hash": manifest["interim_hash"],
        "prices_sha256": manifest["outputs"][ip.PRICES_FILE]["sha256"],
        "window_min_coverage": fcov.technical.window_min_coverage(),
    }
    cov = fcov.compute(prices, intervals, membership.prices_from(), freq, meta)
    fcov.write(cov, args.out_dir)
    print(cov.usable)
    return 0


def _cmd_report_fundamentals_alignment(args: argparse.Namespace) -> int:
    import polars as pl

    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.evaluation import fundamentals_coverage as fcov
    from stockpredictor.evaluation import preregistration
    from stockpredictor.interim import fundamentals as fu_interim
    from stockpredictor.interim import prices as ip
    from stockpredictor.transform import fundamentals as fu
    from stockpredictor.universe import membership

    reported = pl.read_parquet(args.fundamentals_dir / "fundamentals_reported.parquet")
    filings = pl.read_parquet(args.fundamentals_dir / "fundamentals_filings.parquet")
    prices = pl.read_parquet(args.prices_dir / ip.PRICES_FILE)
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    pre = preregistration.load_signed()
    res = fcov.compute(
        reported, filings, prices, intervals, fu_interim.load_financial_entities(),
        fu.load_params(), int(pre["final_test_years"]),
        horizons_cfg.load(REPO_ROOT / "configs").primary,
    )  # fmt: skip
    fcov.write(res, args.fundamentals_dir.name, args.out_dir)
    print(res["rows"])
    return 0


def _cmd_report_fundamentals_features(args: argparse.Namespace) -> int:
    import polars as pl

    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.evaluation import fundamentals_features_report as rep
    from stockpredictor.evaluation import preregistration
    from stockpredictor.features import fundamentals as ff
    from stockpredictor.interim import fundamentals as fu_interim
    from stockpredictor.interim import prices as ip
    from stockpredictor.transform import fundamentals as fu
    from stockpredictor.universe import membership

    ff.load_spec()  # falla si el código y el pre-registro no coinciden
    reported = pl.read_parquet(args.fundamentals_dir / "fundamentals_reported.parquet")
    filings = pl.read_parquet(args.fundamentals_dir / "fundamentals_filings.parquet")
    prices = pl.read_parquet(args.prices_dir / ip.PRICES_FILE)
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    pre = preregistration.load_signed()
    res = rep.compute(
        reported, prices, intervals, fu_interim.load_financial_entities(), fu.load_params(),
        horizons_cfg.load(REPO_ROOT / "configs").primary, filings["available_at"].min(),
        int(pre["min_names_per_date_rankic"]),
    )  # fmt: skip
    rep.write(res, args.fundamentals_dir.name, args.out_dir)
    print(res["rows"])
    return 0


def _resolve_gate(
    args: argparse.Namespace, use: str, interim_dir: Path, log: logging.Logger
) -> Gate | None:
    """Compuerta de entrada (ADR 0062): veredicto vigente o ``--legacy-no-gate`` explícito."""
    import json

    from stockpredictor.validation import gate as gt

    if args.legacy_no_gate:
        log.warning("SIN COMPUERTA: datos sin veredicto de entrada (--legacy-no-gate)")
        return gt.legacy_gate()
    if args.verdict is None:
        log.error("falta --verdict (validate-input --out) o --legacy-no-gate explícito")
        return None
    try:
        im = json.loads((interim_dir / "manifest.json").read_text(encoding="utf8"))
        return gt.check_gate(
            args.verdict, use, im["interim_hash"], args.package, im.get("source_package_hash")
        )
    except gt.GateError as e:
        log.error("COMPUERTA: %s", e)
        return None


def _cmd_build_dataset(args: argparse.Namespace) -> int:
    import hashlib
    import json
    import shutil

    import polars as pl

    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.dataset import assemble as asm
    from stockpredictor.evaluation import preregistration
    from stockpredictor.extraction.manifest import sha256_file
    from stockpredictor.interim import prices as ip
    from stockpredictor.transform import target
    from stockpredictor.universe import membership

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    pre = preregistration.load_signed()
    hz = horizons_cfg.load(REPO_ROOT / "configs")
    if args.horizon not in hz.modelable:
        log.error(
            "horizonte %d sin dataset (horizons.yaml, modelables: %s)", args.horizon, hz.modelable
        )
        return 2
    freq = args.frequency or hz.sampling[args.horizon]
    inter = json.loads((args.interim_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    prices = pl.read_parquet(args.interim_dir / ip.PRICES_FILE)
    events = pl.read_parquet(args.interim_dir / ip.EVENTS_FILE)
    for name in (ip.PRICES_FILE, ip.EVENTS_FILE):
        if sha256_file(args.interim_dir / name) != inter["outputs"][name]["sha256"]:
            log.error("%s no coincide con el manifiesto del interim", name)
            return 2
    im_universe = inter.get("universe")
    if args.universe is None:
        args.universe = im_universe["index_id"] if im_universe else "ibex35"
    elif im_universe and args.universe != im_universe["index_id"]:
        log.error(
            "--universe %s no es el índice del paquete (%s)", args.universe, im_universe["index_id"]
        )
        return 2
    gate = _resolve_gate(args, "train", args.interim_dir, log)
    if gate is None:
        return 2
    extra_meta: dict[str, object] = {"input_gate": gate.to_dict()}
    fund_gate: dict[str, object] | None = None
    if args.fundamentals_dir is not None:
        from stockpredictor.validation import gate as gt

        fman = json.loads((args.fundamentals_dir / "manifest.json").read_text(encoding="utf8"))
        try:
            fund_gate = gt.check_fundamentals_gate(gate, fman)
        except gt.GateError as e:
            log.error("COMPUERTA: %s", e)
            return 2
    val_gate: dict[str, object] | None = None
    if args.valuation_dir is not None:
        from stockpredictor.validation import gate as gt

        if args.fundamentals_dir is None:
            log.error("--valuation-dir exige --fundamentals-dir (P/B, P/S y P/E usan cifras TTM)")
            return 2
        vman = json.loads((args.valuation_dir / "manifest.json").read_text(encoding="utf8"))
        try:
            val_gate = gt.check_valuation_gate(gate, vman)
        except gt.GateError as e:
            log.error("COMPUERTA: %s", e)
            return 2
    if args.universe == "continuo":
        from stockpredictor.transform.panel import sessions_table
        from stockpredictor.universe import continuo as co

        ccfg = co.load_config()
        pfrom = ccfg["prices_from"]
        eligible = pl.read_parquet(args.eligible)
        cal_c = sessions_table(target.price_table(prices.filter(pl.col("date") >= pfrom)))
        intervals = co.eligibility_intervals(eligible, cal_c["date"].to_list())
        extra_meta |= {
            "eligible_sha256": sha256_file(args.eligible),
            "membership_source": ccfg["membership_source"],
            "survivorship_label": ccfg["survivorship_label"],
        }
    elif im_universe:  # interim importado de un paquete: membresía y primera fecha del paquete
        from stockpredictor.interim import from_package as fp

        mpath = args.interim_dir / fp.MEMBERSHIP_FILE
        if sha256_file(mpath) != inter["outputs"][fp.MEMBERSHIP_FILE]["sha256"]:
            log.error("%s no coincide con el manifiesto del interim", fp.MEMBERSHIP_FILE)
            return 2
        intervals = pl.read_parquet(mpath)
        pfrom = dt.date.fromisoformat(im_universe["prices_from"])
    else:
        intervals = membership.build_membership_intervals(
            membership.load_events(args.universe), membership.load_code_map()
        )
        pfrom = membership.prices_from(args.universe)
    min_el = int(pre["min_eligible_names_per_date"])
    df = asm.assemble(
        prices, intervals, pfrom, args.horizon, freq, min_el,
        events=events, exit_events=target.load_exit_events(),
    )  # fmt: skip
    cfg = {
        "horizon_days": args.horizon,
        "frequency": freq,
        "universe": args.universe,
        "prices_from": pfrom.isoformat(),
        "min_eligible_names_per_date": min_el,
        "window_min_coverage": pre["window_min_coverage"],
        "features": list(asm.FEATS),
    }
    cfg_files = {
        n: sha256_file(REPO_ROOT / "configs" / n)
        for n in ("features.yaml", "horizons.yaml", "preregistered.yaml", "target.yaml")
    }
    meta = {
        "universe": args.universe,
        "horizon_days": args.horizon,
        "frequency": freq,
        "is_test_data": False,
        "interim_hash": inter["interim_hash"],
        "prices_sha256": inter["outputs"][ip.PRICES_FILE]["sha256"],
        "events_sha256": inter["outputs"][ip.EVENTS_FILE]["sha256"],
        "config": cfg,
        "config_sha256": cfg_files,
        **extra_meta,
        "config_hash": hashlib.sha256(
            json.dumps([cfg, cfg_files], sort_keys=True).encode()
        ).hexdigest()[:16],
    }
    by_year, _, md = asm.mask_report(df, {"horizonte": args.horizon, "frecuencia": freq, **cfg})
    out = asm.write_dataset(df, args.out_dir / args.universe / f"h{args.horizon}", meta, md)
    if args.fundamentals_dir is not None:
        from stockpredictor.dataset import fundamentals as dfu
        from stockpredictor.interim import fundamentals as fu_interim
        from stockpredictor.transform import fundamentals as fu
        from stockpredictor.transform.panel import sessions_table

        fm = json.loads((args.fundamentals_dir / "manifest.json").read_text(encoding="utf8"))
        reported = pl.read_parquet(args.fundamentals_dir / "fundamentals_reported.parquet")
        px = prices.filter(pl.col("date") >= pfrom)
        cal = sessions_table(target.price_table(px))["date"].to_list()
        table = dfu.build_table(
            df, reported, cal, fu_interim.load_financial_entities(), fu.load_params(), min_el
        )
        dfu.write_table(
            out,
            table,
            {
                "gate": fund_gate,
                "fundamentals_interim_hash": fm["interim_hash"],
                "fundamentals_code_version": fm.get("code_version"),
                "fundamentals_reported_sha256": fm["outputs"]["fundamentals_reported.parquet"][
                    "sha256"
                ],
            },
        )
        log.info("fundamentales añadidos: %d filas", table.height)
        if args.valuation_dir is not None:
            from stockpredictor.dataset import valuation as dva
            from stockpredictor.interim import valuation_from_package as vfp
            from stockpredictor.transform import valuation as tv

            v_shares, v_close, vm = vfp.read_interim(args.valuation_dir)
            vtable = dva.build_table(
                df, reported, v_shares, v_close, px, events, cal,
                fu_interim.load_financial_entities(), fu.load_params(), tv.load_params(), min_el,
            )  # fmt: skip
            dva.write_table(
                out,
                vtable,
                {
                    "gate": val_gate,
                    "valuation_interim_hash": vm["interim_hash"],
                    "valuation_adapter_version": vm.get("adapter_version"),
                    "reconstruct_close_raw": vm.get("reconstruct_close_raw"),
                    "provenance": vm.get("provenance"),
                    "valuation_sha256": {n: v["sha256"] for n, v in vm["outputs"].items()},
                },
            )
            log.info("valoraciones añadidas: %d filas", vtable.height)
    by_year.write_csv(out / "filas_por_anio.csv")
    run_dir = args.runs_dir / f"{dt.datetime.now(dt.UTC):%Y-%m-%d}_cv5_h{args.horizon}_{out.name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(out / asm.MANIFEST_FILE, run_dir / "run.json")
    shutil.copy(out / "informe.md", run_dir / "informe.md")
    log.info("dataset en %s; resumen en %s", out, run_dir)
    print(md)
    return 0


def _cmd_train_eval(args: argparse.Namespace) -> int:
    import json

    from stockpredictor.training import run as tr

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    ds_dir = args.dataset_dir
    if ds_dir is None:  # único dataset del horizonte, si no hay ambigüedad
        cands = sorted(
            (args.datasets_dir / args.universe / f"h{args.horizon}").glob("*/manifest.json")
        )
        if len(cands) != 1:
            log.error("indica --dataset-dir: hay %d datasets para h%d", len(cands), args.horizon)
            return 2
        ds_dir = cands[0].parent
    ds_manifest = json.loads((ds_dir / "manifest.json").read_text(encoding="utf8"))
    if ds_manifest.get("input_gate") is None and not args.legacy_no_gate:
        log.error(
            "el dataset no tiene veredicto de entrada (input_gate): reconstrúyelo con "
            "`build-dataset --verdict` o usa --legacy-no-gate de forma explícita"
        )
        return 2
    try:
        out = tr.run_train_eval(
            ds_dir, args.interim_dir, args.experiments_dir, args.models_dir, args.horizon,
            ablation=args.ablation, candidate_id=args.candidate, universe=args.universe,
            n_perm=args.permutations, n_boot=args.bootstrap, register=not args.no_register,
        )  # fmt: skip
    except (tr.TrialBudgetExceeded, tr.InputMismatch) as e:
        log.error("%s", e)
        return 2
    log.info("run en %s", out)
    print((out / "informe.md").read_text(encoding="utf8"))
    return 0


def _cmd_ablation_fundamentals(args: argparse.Namespace) -> int:
    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.evaluation import fs5_report, preregistration
    from stockpredictor.training import fs5
    from stockpredictor.training import run as tr

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    block = preregistration.load_phase2()
    hs = args.horizons or list(horizons_cfg.load(REPO_ROOT / "configs").confirmatory)
    runs = {}
    try:
        for h in hs:
            ds_dir = fs5.load_dataset_dir(args.datasets_dir, args.universe, h)
            runs[h] = fs5.run_horizon(
                ds_dir, args.interim_dir, args.experiments_dir, h, universe=args.universe,
                n_perm=args.permutations, n_boot=args.bootstrap,
                legacy_no_gate=args.legacy_no_gate,
            )  # fmt: skip
            log.info("h%d: run en %s", h, runs[h])
    except (tr.TrialBudgetExceeded, tr.InputMismatch, fs5.AblationError) as e:
        log.error("%s", e)
        return 2
    verdict = fs5_report.write(fs5_report.load_runs(runs), block, args.out_dir)
    log.info("informe en %s; veredicto: %s", args.out_dir / "informe.md", verdict)
    return 0


def _cmd_report_horizon_curve(args: argparse.Namespace) -> int:
    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.evaluation import horizon_curve
    from stockpredictor.training import fs5, mh4
    from stockpredictor.training import run as tr

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    hs = args.horizons or list(horizons_cfg.load(REPO_ROOT / "configs").modelable)
    ledger = args.experiments_dir / "trials_log.csv"
    try:
        dirs = {h: fs5.load_dataset_dir(args.datasets_dir, args.universe, h) for h in hs}
        plans = [
            mh4.plan_hash(dirs[h], args.interim_dir, h, args.universe, REPO_ROOT / "configs")
            for h in hs
        ]
        chk = mh4.budget_check(plans, ledger, args.universe, REPO_ROOT / "configs")
        for c in chk:
            log.info("h%d (%s): hash %s %s (%d/%d)", c["horizon"], c["role"], c["hash"],
                     "NUEVO" if c["new"] else "ya gastado", c["spent"], c["cap"])  # fmt: skip
        if args.dry_run:
            return 0
        runs = {h: mh4.run_horizon(dirs[h], args.interim_dir, args.experiments_dir, h,
                                   universe=args.universe) for h in hs}  # fmt: skip
    except (tr.TrialBudgetExceeded, tr.InputMismatch, fs5.AblationError, mh4.Mh4Error) as e:
        log.error("%s", e)
        return 2
    after = {}
    for c in chk:
        same = [
            r for r in tr.read_trials(ledger)
            if r["universe_id"] == args.universe and int(r["horizon_days"]) == c["horizon"]
        ]  # fmt: skip
        n = len({r["config_hash"] for r in same})
        after[c["horizon"]] = {"hash": c["hash"], "new": c["new"], "after": n, "cap": c["cap"]}
    out = horizon_curve.run(runs, args.interim_dir, args.out_dir, after,
                            n_perm=args.permutations, n_boot=args.bootstrap)  # fmt: skip
    log.info("informe en %s", out / "informe.md")
    return 0


def _cmd_report_continuo_curve(args: argparse.Namespace) -> int:
    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.training import co2
    from stockpredictor.training import run as tr

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    hs = args.horizons or list(horizons_cfg.load(REPO_ROOT / "configs").modelable)
    ledger = args.experiments_dir / "trials_log.csv"

    def dataset_dir(h: int) -> Path:
        c = sorted((args.datasets_dir / args.universe / f"h{h}").glob("*/manifest.json"))
        if len(c) != 1:
            raise tr.InputMismatch(f"h{h}: {len(c)} datasets de {args.universe}")
        return c[0].parent

    try:
        dirs = {h: dataset_dir(h) for h in hs}
        plans = [co2.plan_hash(dirs[h], args.interim_dir, h, args.universe) for h in hs]
        chk = co2.budget_check(plans, ledger)
        for c in chk:
            log.info(
                "h%d (%s): hash %s %s (%d/%d entre universos)",
                c["horizon"], c["role"], c["hash"],
                "NUEVO" if c["new"] else "ya gastado", c["spent"], c["cap"],
            )  # fmt: skip
        if args.dry_run:
            return 0
        runs = {h: co2.run_horizon(dirs[h], args.interim_dir, args.experiments_dir, h,
                                   universe=args.universe) for h in hs}  # fmt: skip
    except (tr.TrialBudgetExceeded, tr.InputMismatch) as e:
        log.error("%s", e)
        return 2
    from stockpredictor.evaluation import co2_report

    out = co2_report.write_report(
        runs, chk, tr.read_trials(ledger), args.interim_dir, args.out_dir,
        REPO_ROOT / "docs" / "informes" / "mh4" / "curva.csv", args.permutations, args.bootstrap,
    )  # fmt: skip
    log.info("informe en %s", out / "informe.md")
    return 0


def _cmd_backtest(args: argparse.Namespace) -> int:
    from stockpredictor.evaluation import backtest_run as br

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    try:
        out = br.run_backtest_cv10(
            args.cv8_run_dir, args.dataset_dir, args.interim_dir, args.experiments_dir,
            universe=args.universe, n_boot=args.bootstrap,
        )  # fmt: skip
    except br.InputMismatch as e:
        log.error("%s", e)
        return 2
    log.info("backtest en %s", out)
    print((out / "informe.md").read_text(encoding="utf8"))
    return 0


def _cmd_report_vertical_cut(args: argparse.Namespace) -> int:
    import json

    from stockpredictor import horizons as horizons_cfg
    from stockpredictor.evaluation import reports

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    text, diag = reports.build_report(
        args.experiments_dir, args.datasets_dir, args.interim_dir, args.archive_dir,
        universe=args.universe,
        horizons=tuple(args.horizons or horizons_cfg.load(REPO_ROOT / "configs").confirmatory),
        proposal_path=args.out_dir / "propuesta_go_no_go_2.md", n_boot=args.bootstrap,
    )  # fmt: skip
    (args.out_dir / "informe.md").write_text(text, encoding="utf8")
    (args.out_dir / "diagnosticos.json").write_text(
        json.dumps(diag, indent=2, sort_keys=True, default=str), encoding="utf8"
    )
    log.info("informe en %s", args.out_dir / "informe.md")
    return 0


def _cmd_refresh_prices(args: argparse.Namespace) -> int:
    import json
    import shutil

    import yaml

    from stockpredictor.extraction import yahoo, yahoo_tables, yahoo_tickers
    from stockpredictor.interim import prices as ip

    snapshot = args.snapshot or dt.datetime.now(dt.UTC).date().isoformat()
    sdir = yahoo.snapshot_dir(args.raw_dir, snapshot)
    _setup_logging(sdir / "run.log")
    log = logging.getLogger("stockpredictor.cli")
    cfg = yaml.safe_load((REPO_ROOT / "configs" / "inference.yaml").read_text(encoding="utf8"))
    min_interval = args.min_interval or float(cfg["fetch"]["min_interval_seconds"])
    targets, _ = yahoo_tickers.select_targets(
        yahoo_tickers.load_ticker_table(), yahoo_tickers.membership_windows(), None
    )
    if session_may_be_open():
        log.warning("La Bolsa de Madrid puede estar abierta: lanzar después de las 18:00 (Madrid).")
    client = yahoo.YahooClient(
        settings=yahoo.YahooSettings(min_interval=min_interval, max_retries=args.max_retries)
    )
    try:
        summary = yahoo.download_snapshot(targets, args.raw_dir, snapshot, client)
    except yahoo.RunAborted as exc:
        log.error("%s", exc)
        return 2
    log.info("descarga: %s", summary)
    if summary.failed:
        log.error("%d tickers fallaron: no se construye el interim", summary.failed)
        return 1
    yahoo_tables.build_tables(args.raw_dir, snapshot)
    out = ip.build_interim_prices(
        args.raw_dir, args.out_dir, [*args.base_snapshot, snapshot], args.bolsamania_snapshot
    )
    run_dir = args.runs_dir / f"{dt.datetime.now(dt.UTC):%Y-%m-%d}_cv4_refresh_{out.name}"
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(out / ip.MANIFEST_FILE, run_dir / "run.json")
    log.info("interim en %s", out)
    print(out)
    print(json.loads((out / ip.MANIFEST_FILE).read_text(encoding="utf8"))["summary"])
    return 0


def _cmd_predict_baselines(args: argparse.Namespace) -> int:
    from zoneinfo import ZoneInfo

    from stockpredictor.inference import baselines as ib
    from stockpredictor.universe import membership

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    as_of = args.as_of or dt.datetime.now(ZoneInfo("Europe/Madrid")).date()
    interim_dir = args.interim_dir or ib.latest_interim_dir(args.interim_root)
    gate = _resolve_gate(args, "infer", interim_dir, log)
    if gate is None:
        return 3
    intervals = membership.build_membership_intervals(
        membership.load_events(), membership.load_code_map()
    )
    try:
        res = ib.predict_and_archive(
            interim_dir,
            intervals,
            as_of,
            archive_root=args.archive_dir,
            models_dir=args.models_dir,
            runs_dir=args.runs_dir,
            prices_from=membership.prices_from(),
        )
    except (ib.BlockedError, ib.TestDataError) as exc:
        log.error("BLOQUEADO, no se predice: %s", exc)
        return 3
    for w in res.prediction.warnings:
        log.warning("%s", w)
    a = res.appended
    log.info(
        "sesión %s (datos hasta %s): %d filas; nuevas %d, ya archivadas %d, con otros datos %d",
        res.prediction.decision_date, res.prediction.data_as_of, res.prediction.rows.height,
        a.written, a.skipped_identical, a.skipped_other_data,
    )  # fmt: skip
    print(res.run_dir)
    return 0


def _cmd_init_input_template(args: argparse.Namespace) -> int:
    from stockpredictor.intake import templates

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    try:
        files = templates.write_template(args.out, args.profile, args.with_optional)
    except FileExistsError as e:
        log.error("%s", e)
        return 2
    log.info("plantilla en %s (%d ficheros); empieza por LEEME.md", args.out, len(files))
    return 0


def _cmd_ingest_input(args: argparse.Namespace) -> int:
    from stockpredictor.intake import ingest

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    result = ingest.ingest_package(args.input, args.out, args.profile, args.delimiter)
    print((args.out / ingest.REPORT_FILE).read_text(encoding="utf8"))
    if not result["ok"]:
        log.error("paquete rechazado; informe en %s", args.out / ingest.REPORT_FILE)
        return 2
    log.info("paquete ingerido en %s (hash %s)", args.out, result["package_hash"][:16])
    return 0


def _cmd_import_package(args: argparse.Namespace) -> int:
    from stockpredictor.interim import from_package as fp

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        out = fp.import_package(args.package, args.out)
        fund_out = None
        if (args.package / "fundamentals_reported.parquet").exists():
            from stockpredictor.interim import fundamentals_from_package as ffp

            args.fundamentals_out.mkdir(parents=True, exist_ok=True)
            fund_out = ffp.import_fundamentals(args.package, args.fundamentals_out)
        val_out = None
        if (args.package / "shares_outstanding.parquet").exists():
            from stockpredictor.interim import valuation_from_package as vfp

            args.valuation_out.mkdir(parents=True, exist_ok=True)
            val_out = vfp.import_valuation(
                args.package, args.valuation_out, args.reconstruct_close_raw
            )
    except fp.PackageImportError as e:
        log.error("%s", e)
        return 2
    print(f"interim en {out}")
    if fund_out is not None:
        print(f"interim de fundamentales en {fund_out}")
    if val_out is not None:
        print(f"interim de valoraciones en {val_out}")
    return 0


def _cmd_export_legacy_package(args: argparse.Namespace) -> int:
    from stockpredictor.intake import convert_legacy

    _setup_logging(None)
    res = convert_legacy.export_legacy_package(
        args.interim_dir,
        REPO_ROOT / "data" / "reference",
        REPO_ROOT / "configs" / "markets" / f"{args.index}.yaml",
        args.out,
        args.index,
        args.profile,
        args.fundamentals_dir,
    )
    print(f"paquete en {args.out}; package_hash {res['package_hash']}")
    print(f"deriva del interim {res['source_interim_hash']}")
    return 0


def _cmd_validate_input(args: argparse.Namespace) -> int:
    from stockpredictor.validation import verdict as vd
    from stockpredictor.validation.runner import validate_and_judge

    _setup_logging(None)
    report, verdict = validate_and_judge(
        args.package, args.use, args.profile, args.reference_date, not args.no_probe
    )
    text = vd.render_verdict(verdict) + "\n## Hallazgos\n\n" + report.render()
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "validation_report.md").write_text(text, encoding="utf8")
        (args.out / "verdict.json").write_text(verdict.to_json(), encoding="utf8")
    print(text)
    return verdict.exit_code


def _read_table_file(path: Path, dates: tuple[str, ...]) -> Any:
    import polars as pl

    if path.suffix == ".parquet":
        return pl.read_parquet(path)
    return pl.read_csv(path, schema_overrides=dict.fromkeys(dates, pl.Date))


def _cmd_derive_shares(args: argparse.Namespace) -> int:
    import json

    from stockpredictor.intake import derive_shares as dsh

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    try:
        capital = _read_table_file(args.capital, ("as_of_date", "available_at"))
        nominal = _read_table_file(args.nominal, ("valid_from",))
        ok, rejected, summary = dsh.derive_shares(capital, nominal)
    except (ValueError, OSError) as e:
        log.error("%s", e)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    if args.format == "parquet":
        ok.write_parquet(args.out / "shares_outstanding.parquet")
    else:
        ok.write_csv(args.out / "shares_outstanding.csv")
    rejected.write_csv(args.out / "shares_rejected.csv")
    (args.out / "derive_shares_summary.json").write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf8"
    )
    print(json.dumps(summary, indent=2, default=str))
    return 0 if rejected.height == 0 else 1


def _cmd_verify_closes(args: argparse.Namespace) -> int:
    import json

    import polars as pl

    from stockpredictor.quality.input_spec import load_thresholds
    from stockpredictor.transform import valuation as tv
    from stockpredictor.validation import package as pk
    from stockpredictor.validation import verify_closes as vc

    _setup_logging(None)
    log = logging.getLogger("stockpredictor.cli")
    manifest, tables, _as_of, _prof, l0 = pk.load_package(args.package)
    errors = [f.render() for f in l0 if f.severity == "error"]
    if manifest is None or errors or "prices_daily" not in tables:
        log.error("paquete inválido (L0): %s", "; ".join(errors or ["sin manifiesto"]))
        return 2
    th = load_thresholds()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.points is None:
        cfg = tv.load_config()["verification"]
        n = args.n or int(th["min_verification_sample"])
        sample, cov = vc.build_sample(tables, n, args.seed, cfg)
        sample.write_csv(args.out / "verification_sample.csv")
        (args.out / "sample_coverage.json").write_text(
            json.dumps(cov, indent=2, default=str), encoding="utf8"
        )
        print(f"muestra de {sample.height} puntos en {args.out / 'verification_sample.csv'}")
        for u in cov["unmet"]:
            print(f"AVISO: {u}")
        print("Rellena `value`, `source`, `source_ref` y `source_independent_of` con una fuente")
        print("independiente y vuelve a ejecutar con --points.")
        return 0 if not cov["unmet"] else 1
    if args.points.suffix == ".parquet":
        points = pl.read_parquet(args.points)
    else:
        points = pl.read_csv(
            args.points,
            schema_overrides={
                "date": pl.Date, "value": pl.Float64, "source": pl.String,
                "source_ref": pl.String, "source_independent_of": pl.String,
            },
        )  # fmt: skip
    provider = ((manifest.get("tables") or {}).get("prices_daily") or {}).get("provider")
    rep = vc.hit_report(points, tables, th, str(provider) if provider else None)
    (args.out / "verification_report.json").write_text(
        json.dumps(rep, indent=2, default=str), encoding="utf8"
    )
    text = vc.render_report(rep)
    (args.out / "verification_report.md").write_text(text, encoding="utf8")
    print(text)
    return 0 if rep["meets_all"] else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "verify-closes":
        return _cmd_verify_closes(args)
    if args.command == "derive-shares":
        return _cmd_derive_shares(args)
    if args.command == "import-package":
        return _cmd_import_package(args)
    if args.command == "export-legacy-package":
        return _cmd_export_legacy_package(args)
    if args.command == "extract-prices-yahoo":
        return _cmd_extract(args)
    if args.command == "report-prices-yahoo":
        return _cmd_report(args)
    if args.command == "extract-prices-bolsamania":
        return _cmd_extract_bolsamania(args)
    if args.command == "extract-fundamentals-cnmv":
        return _cmd_extract_cnmv(args)
    if args.command == "report-fundamentals-cnmv":
        return _cmd_report_cnmv(args)
    if args.command == "report-prices-bolsamania":
        return _cmd_report_bolsamania(args)
    if args.command == "report-p1-0":
        return _cmd_report_p1_0(args)
    if args.command == "report-mh2":
        return _cmd_report_mh2(args)
    if args.command == "report-mh3":
        return _cmd_report_mh3(args)
    if args.command == "extract-prices-continuo":
        return _cmd_extract_continuo(args)
    if args.command == "report-continuo-curve":
        return _cmd_report_continuo_curve(args)
    if args.command == "build-continuo-universe":
        return _cmd_build_continuo_universe(args)
    if args.command == "report-continuo":
        return _cmd_report_continuo(args)
    if args.command == "report-features-coverage":
        return _cmd_report_features_coverage(args)
    if args.command == "build-interim-prices":
        return _cmd_build_interim_prices(args)
    if args.command == "build-interim-fundamentals":
        return _cmd_build_interim_fundamentals(args)
    if args.command == "report-fundamentals-alignment":
        return _cmd_report_fundamentals_alignment(args)
    if args.command == "report-fundamentals-features":
        return _cmd_report_fundamentals_features(args)
    if args.command == "build-dataset":
        return _cmd_build_dataset(args)
    if args.command == "train-eval":
        return _cmd_train_eval(args)
    if args.command == "ablation-fundamentals":
        return _cmd_ablation_fundamentals(args)
    if args.command == "report-horizon-curve":
        return _cmd_report_horizon_curve(args)
    if args.command == "backtest":
        return _cmd_backtest(args)
    if args.command == "report-vertical-cut":
        return _cmd_report_vertical_cut(args)
    if args.command == "refresh-prices":
        return _cmd_refresh_prices(args)
    if args.command == "predict-baselines":
        return _cmd_predict_baselines(args)
    if args.command == "init-input-template":
        return _cmd_init_input_template(args)
    if args.command == "ingest-input":
        return _cmd_ingest_input(args)
    if args.command == "validate-input":
        return _cmd_validate_input(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
