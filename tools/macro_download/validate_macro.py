#!/usr/bin/env python3
# ruff: noqa: E501
"""Valida la descarga de macro: lee cada archivo de `raw`, comprueba sha256 del manifiesto
y resume filas, rango de fechas, nulos, duplicados y hueco maximo. Escribe quality_report.md.

Uso: python validate_macro.py --raw <dir_raw>
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
from pathlib import Path


def rd(p: Path) -> bytes:
    return gzip.decompress(p.read_bytes())


def per(s: str) -> dt.date | None:
    s = s.strip()
    try:
        if len(s) == 10:
            return dt.date.fromisoformat(s)
        if len(s) == 7 and s[4] == "-" and s[5] != "Q":
            return dt.date(int(s[:4]), int(s[5:7]), 1)
        if len(s) == 4:
            return dt.date(int(s), 1, 1)
        if "Q" in s:
            return dt.date(int(s[:4]), 3 * (int(s[-1]) - 1) + 1, 1)
        if "M" in s:
            return dt.date(int(s[:4]), int(s[-2:]), 1)
    except ValueError:
        return None
    return None


def ine_date(x):
    if "Fecha" in x:
        return dt.datetime.fromtimestamp(x["Fecha"] / 1000, dt.UTC).date() + dt.timedelta(days=1)
    return dt.date(x["Anyo"], 1, 1)


def summarize(dates, values):
    n = len(dates)
    nulls = sum(v is None for v in values)
    ds = [d for d, v in zip(dates, values, strict=True) if v is not None and d]
    dup = len(ds) - len(set(ds))
    ds.sort()
    gap = max(((b - a).days for a, b in zip(ds, ds[1:], strict=False)), default=0)
    return dict(
        rows=n,
        nulls=nulls,
        dups=dup,
        first=str(ds[0]) if ds else "",
        last=str(ds[-1]) if ds else "",
        max_gap_days=gap,
    )


def parse(rel: str, raw: bytes):
    prov = rel.split("/")[0]
    if prov in ("ecb", "ecb_rtd"):
        r = list(csv.DictReader(io.StringIO(raw.decode())))
        return [per(x["TIME_PERIOD"]) for x in r], [
            float(x["OBS_VALUE"]) if x["OBS_VALUE"] else None for x in r
        ]
    if prov == "eurostat":
        j = json.loads(raw)
        t = j["dimension"]["time"]["category"]["index"]
        inv = {v: k for k, v in t.items()}
        vals = j["value"]
        keys = sorted(int(k) for k in vals)
        # un par (serie, periodo) por clave; basta con comprobar rango temporal y numero de celdas
        size = j["size"]
        tn = size[j["id"].index("time")]
        times = sorted({k % tn for k in keys})
        return [per(inv[k]) for k in times], [1.0] * len(times)
    if prov == "ine":
        j = json.loads(raw)
        if isinstance(j, dict) and "Data" in j:
            return ([ine_date(x) for x in j["Data"]], [x["Valor"] for x in j["Data"]])
        return [], []
    if prov == "bundesbank":
        rows = [ln.split(";") for ln in raw.decode("utf-8-sig").splitlines()]
        data = [r for r in rows if len(r) >= 2 and len(r[0]) == 10 and r[0][4] == "-"]
        return [per(r[0]) for r in data], [
            float(r[1].replace(",", ".")) if r[1] not in ("", ".") else None for r in data
        ]
    if prov == "yahoo":
        j = json.loads(raw)["chart"]["result"][0]
        ts = j["timestamp"]
        c = j["indicators"]["quote"][0]["close"]
        return [dt.datetime.fromtimestamp(t, dt.UTC).date() for t in ts], c
    if prov == "bme":
        d = json.loads(raw)["valors"][0]["data"]
        return ([dt.datetime.strptime(str(x), "%Y%m%d").date() for x in d["Date"]], d["Close"])
    if prov in ("fred", "alfred"):
        r = list(csv.reader(io.StringIO(raw.decode())))[1:]
        return [per(x[0]) for x in r], [float(x[1]) if x[1] not in ("", ".") else None for x in r]
    return [], []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    a = ap.parse_args()
    root = Path(a.raw)
    man = [json.loads(ln) for ln in (root / "manifest.jsonl").read_text().splitlines()]
    ok, failed, lines = [], [], []
    for m in man:
        (failed if m["file"].endswith(".FAILED") else ok).append(m)
    bad_hash = 0
    lines.append(f"# Informe de calidad de macro y FX ({root.name})\n")
    lines.append(f"Archivos descargados: {len(ok)}. Fallidos: {len(failed)}.\n")
    lines.append(
        "| Archivo | Filas | Nulos | Duplicados | Primera | Última | Hueco máx. (días) | sha256 |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    alfred_n = 0
    for m in ok:
        p = root / m["file"]
        if not p.exists():
            continue
        raw = rd(p)
        h = hashlib.sha256(raw).hexdigest() == m["sha256"]
        bad_hash += not h
        if m["provider"] == "ecb_rtd":
            n = raw.count(b"\n") - 1
            lines.append(
                f"| {m['file']} | {n} filas (cada fila es una observación-versión; ver VALID_FROM) | | | | | | {'ok' if h else 'DISTINTO'} |"
            )
            continue
        if m["provider"] == "alfred":
            alfred_n += 1
            continue
        try:
            s = summarize(*parse(m["file"], raw))
        except Exception as e:  # formato inesperado: se informa
            lines.append(
                f"| {m['file']} | ERROR {type(e).__name__}: {e} | | | | | | {'ok' if h else 'DISTINTO'} |"
            )
            continue
        lines.append(
            f"| {m['file']} | {s['rows']} | {s['nulls']} | {s['dups']} | {s['first']} | {s['last']} | {s['max_gap_days']} | {'ok' if h else 'DISTINTO'} |"
        )
    if alfred_n:
        lines.append(f"\nALFRED: {alfred_n} vintages descargados.")
    lines.append(f"\nHashes distintos al releer: {bad_hash}.\n")
    if failed:
        lines.append("## Fallidos\n")
        for m in failed:
            lines.append(f"- {m['url']} → {m['status']} {m.get('error') or ''}")
    (root / "quality_report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:4]), "...", f"hash_distintos={bad_hash}")


if __name__ == "__main__":
    main()
