# ruff: noqa: E501
"""CO-2: consistencia con el IBEX y tamaño del universo del Continuo (anexo del informe).

El IBEX es un subconjunto del Continuo líquido: la comparación es de **consistencia, no de
confirmación** (comparten ciclo, precios y años; ADR 0050 y plan CO-2).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import polars as pl

from stockpredictor.evaluation import horizon_curve as hc
from stockpredictor.universe import membership


def _f(v: float | None, nd: int = 3) -> str:
    return "n/d" if v is None or not math.isfinite(v) else f"{v:.{nd}f}".replace(".", ",")


def consistency_section(co_curve: Path, ibex_curve: Path, run_dirs: dict[int, Path]) -> str:
    co = pl.read_csv(co_curve)
    ib = pl.read_csv(ibex_curve)
    out = [
        "## Consistencia con el IBEX (no es confirmación)",
        "",
        "El IBEX (informe MH-4, ADR 0060) es un subconjunto del Continuo líquido: mismos precios, mismos años, mismo ciclo. "
        "La tabla solo dice si el signo y el orden de magnitud se mantienen al ampliar el universo; no suma evidencia independiente.",
        "",
        "| señal | h | RankIC IBEX | RankIC Continuo | MDE IBEX | MDE Continuo | p máx-t IBEX | p máx-t Continuo |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in hc.SIGNALS:
        for h in sorted(run_dirs):
            a = ib.filter((pl.col("signal") == s) & (pl.col("horizon") == h))
            b = co.filter((pl.col("signal") == s) & (pl.col("horizon") == h))
            if a.is_empty() or b.is_empty():
                continue
            ra, rb = a.row(0, named=True), b.row(0, named=True)
            out.append(
                f"| {hc.NAMES[s]} | {h} | {_f(ra['mean_ic'])} | {_f(rb['mean_ic'])} | {_f(ra['mde'])} | {_f(rb['mde'])} | {_f(ra['p_maxt'])} | {_f(rb['p_maxt'])} |"
            )
    ev, cm = membership.load_events(), membership.load_code_map()
    iv = membership.build_membership_intervals(ev, cm)
    out += [
        "",
        "## Tamaño del universo evaluado y peso del IBEX",
        "",
        "Filas fuera de muestra (las de test del Ridge, comunes a las cuatro señales): empresas por fecha de decisión y parte que era miembro del IBEX en esa fecha.",
        "",
        "| h | fechas de test | empresas por fecha (media) | mínimo | máximo | % filas miembro IBEX |",
        "|---|---|---|---|---|---|",
    ]
    for h, d in sorted(run_dirs.items()):
        p = pl.read_parquet(d / "predictions.parquet").filter(
            pl.all_horizontal([pl.col(s).is_not_null() for s in hc.SIGNALS])
        )
        per = p.group_by("date").agg(n=pl.len())
        j = p.join(iv, on="company_id", how="left")
        inside = (
            j.filter(
                pl.col("valid_from").is_not_null()
                & (pl.col("valid_from") <= pl.col("date"))
                & (pl.col("valid_to").is_null() | (pl.col("date") < pl.col("valid_to")))
            )
            .select("company_id", "date")
            .unique()
            .height
        )
        out.append(
            f"| {h} | {per.height} | {_f(float(per.select(pl.col('n').mean()).item()), 1)} | {int(per.select(pl.col('n').min()).item())} | {int(per.select(pl.col('n').max()).item())} | {_f(100 * inside / p.height, 1)} % |"
        )
    out.append("")
    return "\n".join(out)


NOTE = (
    "Candidato: `ridge_price` (las 8 features de precio, rejilla de alfa y configuración de MH-4) "
    "sobre el universo `continuo` (liquidez ≥ 1 M€/día, ADR 0053): **un hash nuevo por horizonte** "
    "porque cambia el universo (ADR 0050). "
)
SURVIVORSHIP = "sesgo de supervivencia reforzado"


def write_report(
    runs: dict[int, Path], chk: list[dict[str, Any]], trials: list[dict[str, str]],
    interim_dir: Path, out_dir: Path, ibex_curve: Path, n_perm: int, n_boot: int,
) -> Path:  # fmt: skip
    """Curva de horizontes del Continuo (mismo código que MH-4) más el anexo de consistencia."""
    after = {}
    for c in chk:
        h = c["horizon"]
        n = len({r["config_hash"] for r in trials if int(r["horizon_days"]) == h})
        mine = any(
            r["config_hash"] == c["hash"] and r["run_dir"].startswith("co2_") for r in trials
        )
        after[h] = {"hash": c["hash"], "new": c["new"] or mine, "after": n, "cap": c["cap"]}
    out = hc.run(
        runs, interim_dir, out_dir, after, n_perm=n_perm, n_boot=n_boot,
        label="Mercado Continuo líquido", step="CO-2", survivorship=SURVIVORSHIP, cand_note=NOTE,
    )  # fmt: skip
    extra = consistency_section(out / "curva.csv", ibex_curve, runs)
    marker = "## Qué no se puede concluir"
    report = out / "informe.md"
    report.write_text(
        report.read_text(encoding="utf8").replace(marker, extra + "\n" + marker, 1),
        encoding="utf8",
    )
    return out
