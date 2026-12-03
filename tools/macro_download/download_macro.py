#!/usr/bin/env python3
# ruff: noqa: E501
"""Descarga de macro, FX y mercado para el IBEX 35 a `raw` con manifiesto.

Herramienta autonoma (solo biblioteca estandar), fuera del nucleo del pipeline
(decision de Enrique, 2026-12-01: la extraccion sale del nucleo). Cada respuesta se
guarda tal cual (gzip) con proveedor, URL, fecha de descarga, bytes y sha256. Reanudable:
lo ya descargado no se vuelve a pedir. Se para tras 5 errores consecutivos.

Uso:
  python download_macro.py --out <dir_raw> [--stage fast|rtd|alfred|all]
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (research; stockpredictor)"
ECB = "https://data-api.ecb.europa.eu/service/data"
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
INE = "https://servicios.ine.es/wstempus/js/ES"
BUBA = "https://api.statistiken.bundesbank.de/rest/data"
ALFRED = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart"

ECB_FULL = "?format=csvdata"
ECB_SERIES = {
    # FX (referencia BCE, 14:15 CET, desde 1999)
    **{
        f"EXR_D_{c}_EUR": f"EXR/D.{c}.EUR.SP00.A"
        for c in [
            "USD",
            "GBP",
            "CHF",
            "JPY",
            "CNY",
            "BRL",
            "MXN",
            "ARS",
            "TRY",
            "CAD",
            "AUD",
            "PLN",
        ]
    },
    # Tipos oficiales y mercado monetario
    "FM_DFR": "FM/B.U2.EUR.4F.KR.DFR.LEV",
    "FM_MRR": "FM/B.U2.EUR.4F.KR.MRR_FR.LEV",
    "FM_MLF": "FM/B.U2.EUR.4F.KR.MLFR.LEV",
    "EST_ESTR": "EST/B.EU000A2X2A25.WT",
    **{f"FM_EURIBOR{t}": f"FM/M.U2.EUR.RT.MM.EURIBOR{t}D_.HSTA" for t in ["1M", "3M", "6M", "1Y"]},
    # Curva soberana zona euro (AAA y todos los emisores)
    **{f"YC_AAA_{t}": f"YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_{t}" for t in ["3M", "2Y", "5Y", "10Y"]},
    **{f"YC_ALL_{t}": f"YC/B.U2.EUR.4F.G_N_C.SV_C_YM.SR_{t}" for t in ["2Y", "5Y", "10Y"]},
    # Bono a 10 anios por pais (criterio de convergencia, mensual)
    **{
        f"IRS_10Y_{c}": f"IRS/M.{c}.L.L40.CI.0000.EUR.N.Z"
        for c in ["ES", "DE", "IT", "FR", "PT", "U2"]
    },
    # Inflacion IPCA
    "ICP_ES_ANR": "ICP/M.ES.N.000000.4.ANR",
    "ICP_ES_INX": "ICP/M.ES.N.000000.4.INX",
    "ICP_ES_CORE_ANR": "ICP/M.ES.N.XEF000.4.ANR",
    "ICP_EA_ANR": "ICP/M.U2.N.000000.4.ANR",
    "ICP_EA_INX": "ICP/M.U2.N.000000.4.INX",
    "ICP_EA_CORE_ANR": "ICP/M.U2.N.XEF000.4.ANR",
    # PIB real trimestral y paro armonizado
    "MNA_GDP_ES": "MNA/Q.Y.ES.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.N",
    "MNA_GDP_EA": "MNA/Q.Y.I9.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.N",
    "LFSI_UNE_ES": "LFSI/M.ES.S.UNEHRT.TOTAL0.15_74.T",
    "LFSI_UNE_EA": "LFSI/M.I9.S.UNEHRT.TOTAL0.15_74.T",
}

EUROSTAT_DATASETS = {
    "une_rt_m": "geo=ES&geo=EA20",
    "ei_bssi_m_r2": "geo=ES&geo=EA20",
    "ei_bsco_m": "geo=ES&geo=EA20",
    "sts_inpr_m": "geo=ES&geo=EA20&unit=I21&s_adj=SCA&nace_r2=B-D",
    "namq_10_gdp": "geo=ES&geo=EA20&na_item=B1GQ",
    "prc_hicp_manr": "geo=ES&geo=EA20&coicop=CP00",
}

INE_SERIES = [
    "IPC251852",
    "IPC251856",
    "IPC206449",
    "IPC290750",
    "EPA815",
    "EPA387794",
    "CNTR6597",
    "CNTR6599",
]

BUBA_SERIES = {"BUBA_BUND_10Y_SVENSSON": "BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A"}

YAHOO_SYMBOLS = ["^IBEX", "^STOXX50E", "^STOXX", "^VIX", "^GSPC", "^NDX", "EURUSD=X"]

BME_FQS = "https://www.bolsasymercados.es/fqs/charts.json"
BME_INDICES = {
    "IBEX35_PRICE": "ES0SI0000005",
    "IBEX35_TOTAL_RETURN": "ES0SI0000047",
    "IBEX35_NET_RETURN": "ES0SI0000062",
}

FRED_NO_VINTAGE = ["VIXCLS", "DGS10", "DGS2", "DFF", "DCOILBRENTEU"]
# Series ALFRED con rejilla mensual de vintages (una llamada por vintage_date)
ALFRED_VINTAGE_SERIES = [
    "CPIAUCSL",
    "UNRATE",
    "GDPC1",
    "LRHUTTTTESM156S",
    "CPALTT01ESM659N",
    "LRHUTTTTEZM156S",
]
ALFRED_FIRST_VINTAGE = (2000, 1)


class Fetcher:
    def __init__(self, out: Path, min_interval: float = 1.0):
        self.out = out
        self.min_interval = min_interval
        self.last = 0.0
        self.errors = 0
        self.manifest_path = out / "manifest.jsonl"
        self.done = set()
        if self.manifest_path.exists():
            for line in self.manifest_path.read_text().splitlines():
                self.done.add(json.loads(line)["file"])

    def get(
        self, provider: str, name: str, url: str, ext: str = "csv", ok_status=(200,), soft_fail=()
    ) -> bool:
        rel = f"{provider}/{name}.{ext}.gz"
        if rel in self.done:
            return True
        wait = self.min_interval - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.time()
        status, body, err = None, b"", None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=120) as r:
                    status, body = r.status, r.read()
                break
            except urllib.error.HTTPError as e:
                status, err = e.code, str(e)
                if 400 <= e.code < 500 and e.code != 429:
                    break
                time.sleep(30 * (attempt + 1))
            except Exception as e:  # red
                err = str(e)
                time.sleep(15 * (attempt + 1))
        rec = {
            "file": rel,
            "provider": provider,
            "url": url,
            "status": status,
            "retrieved_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "error": err,
        }
        if status in ok_status and body:
            dest = self.out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(gzip.compress(body, 6, mtime=0))
            self.errors = 0
        else:
            rec["file"] = rel + ".FAILED"
            if status not in soft_fail:
                self.errors += 1
            print(f"FALLO {status} {url} {err}", file=sys.stderr)
            if self.errors >= 5:
                raise SystemExit("5 errores seguidos: parada (reanudable)")
        with self.manifest_path.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        return rec["file"] == rel


def vintage_grid(step: int = 1):
    """Ultimo dia de cada `step` meses desde 2000-01 (1 = mensual, 3 = trimestral)."""
    y, m = ALFRED_FIRST_VINTAGE
    k = 0
    today = dt.date.today()
    while (y, m) <= (today.year, today.month):
        nm = (y + (m // 12), m % 12 + 1)
        last = dt.date(nm[0], nm[1], 1) - dt.timedelta(days=1)
        if k % step == step - 1 or step == 1:
            yield min(last, today)
        k += 1
        y, m = nm


def stage_fast(f: Fetcher):
    for name, key in ECB_SERIES.items():
        f.get("ecb", name, f"{ECB}/{key}{ECB_FULL}")
    for ds, flt in EUROSTAT_DATASETS.items():
        f.get("eurostat", ds, f"{EUROSTAT}/{ds}?{flt}", ext="json")
    for code in INE_SERIES:
        f.get("ine", f"DATOS_SERIE_{code}", f"{INE}/DATOS_SERIE/{code}?nult=5000", ext="json")
        f.get("ine", f"SERIE_{code}", f"{INE}/SERIE/{code}", ext="json")
    for name, key in BUBA_SERIES.items():
        f.get("bundesbank", name, f"{BUBA}/{key}?format=csv")
    for s in YAHOO_SYMBOLS:
        q = urllib.parse.quote(s)
        # period1/period2 en vez de range=max: con range=max Yahoo degrada 1d a mensual
        f.get(
            "yahoo",
            s.replace("^", "").replace("=", "_") + "_1d",
            f"{YAHOO}/{q}?period1=0&period2={int(time.time())}&interval=1d&events=div%2Csplit",
            ext="json",
        )
    for sid in FRED_NO_VINTAGE:
        f.get("fred", sid, f"{FRED}?id={sid}")


def stage_bme(f: Fetcher):
    # Indices IBEX 35 (precio, retorno total y neto) desde la API de la web de BME
    end = dt.date.today().strftime("%Y%m%d")
    for name, isin in BME_INDICES.items():
        f.get(
            "bme",
            name,
            f"{BME_FQS}?select=ISIN&where=ISIN%3D{isin}&netting=1440"
            f"&columns=Date%2COpen%2CClose%2CHigh%2CLow&fromdate=19900101&todate={end}",
            ext="json",
        )


def stage_rtd(f: Fetcher):
    # ECB Real-Time Database: todas las series con historial de revisiones (VALID_FROM/VALID_TO)
    f.get(
        "ecb_rtd",
        "RTD_all_history",
        f"{ECB}/RTD?includeHistory=true&format=csvdata&detail=dataonly",
    )
    f.get("ecb_rtd", "RTD_all_current", f"{ECB}/RTD?format=csvdata")


def stage_alfred(f: Fetcher, series=None, step: int = 1):
    for sid in series or ALFRED_VINTAGE_SERIES:
        for v in vintage_grid(step):
            f.get(
                "alfred",
                f"{sid}/{v.isoformat()}",
                f"{ALFRED}?id={sid}&vintage_date={v.isoformat()}",
                soft_fail=(404,),
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--series", help="ALFRED: lista separada por comas (por defecto, todas)")
    ap.add_argument("--grid-months", type=int, default=1, help="ALFRED: 1 mensual, 3 trimestral")
    ap.add_argument("--stage", default="all", choices=["fast", "bme", "rtd", "alfred", "all"])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    f = Fetcher(out)
    if a.stage in ("fast", "all"):
        stage_fast(f)
    if a.stage in ("bme", "all"):
        stage_bme(f)
    if a.stage in ("rtd", "all"):
        stage_rtd(f)
    if a.stage in ("alfred", "all"):
        stage_alfred(f, a.series.split(",") if a.series else None, a.grid_months)


if __name__ == "__main__":
    main()
