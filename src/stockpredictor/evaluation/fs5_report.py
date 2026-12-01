# ruff: noqa: E501
"""Informe de FS-5: Holm sobre la familia confirmatoria, veredicto y tablas (ADR 0051)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from stockpredictor.evaluation import multiplicity as mp
from stockpredictor.evaluation import significance

SURV = significance.SURVIVORSHIP_TAG
FUND_PREFIXES = (
    "roe_ttm", "roa_ttm", "net_margin_ttm", "debt_to_assets", "revenue_growth_yoy",
    "net_income_growth_yoy", "accruals_to_assets", "days_since_report",
)  # fmt: skip


def load_runs(run_dirs: dict[int, Path]) -> dict[int, dict[str, Any]]:
    return {h: json.loads((d / "run.json").read_text(encoding="utf8")) for h, d in run_dirs.items()}


def family(runs: dict[int, dict[str, Any]], block: dict[str, Any]) -> list[dict[str, Any]]:
    """Contrastes confirmatorios con p ajustado de Holm y columna deflactada."""
    alpha = float(block["multiplicity"]["alpha_familywise"])
    items = []
    for x in block["multiplicity"]["confirmatory_family"]:
        h = int(x["horizon_days"])
        if h not in runs:
            continue
        key = f"pred_{x['candidate']}_vs_{x['against']}"
        r = runs[h]["results"]["contrasts"][key]
        net = runs[h]["results"]["net"]["signals"][f"pred_{x['candidate']}"]["today/mid"]
        p = float(r.get("bootstrap", {}).get("p", float("nan")))
        items.append(
            {
                "horizon": h, "key": key, "p_boot": p,
                "p_sub": float(r.get("subsample", {}).get("p_primary", float("nan"))),
                "diff": float(r.get("subsample", {}).get("mean_ic", float("nan"))),
                "diff_all_dates": float(r.get("mean_diff_all_dates", float("nan"))),
                "net_diff": float(net["ann_diff_vs_reference"]),
                "trials": int(runs[h]["meta"]["trials_at_horizon_after_run"]),
                "mde": float(r.get("mde", float("nan"))), "label": r.get("label"),
            }
        )  # fmt: skip
    adj = mp.holm_adjust([i["p_boot"] for i in items])
    for i, a in zip(items, adj, strict=True):
        i["p_holm"] = a
        i["holm_rejects"] = a <= alpha
        i["p_deflated"] = mp.bonferroni_by_hashes(i["p_boot"], i["trials"])
        i["meets"] = bool(i["holm_rejects"] and i["diff"] > 0 and i["net_diff"] > 0)
    return items


def verdict(items: list[dict[str, Any]], block: dict[str, Any]) -> str:
    sc = block["success_criterion"]
    return sc["label_if_met"] if any(i["meets"] for i in items) else sc["label_if_not_met"]


def _f(v: Any, nd: int = 3) -> str:
    return "n/d" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{nd}f}"


def _pct(v: Any, nd: int = 1) -> str:
    return "n/d" if v is None or not math.isfinite(v) else f"{100 * v:.{nd}f} %"


def render(runs: dict[int, dict[str, Any]], block: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    items = family(runs, block)
    v = verdict(items, block)
    out = [
        "# FS-5: ablación pre-registrada, precio frente a fundamentales (IBEX 35)",
        "",
        f"**{SURV}.** Investigación cuantitativa; ninguna cifra es una recomendación de inversión. "
        "Test final **no abierto**. Costes y liquidez: supuestos (ADR 0028).",
        "",
        f"## Veredicto pre-registrado: **{v}**",
        "",
        "Criterio (ADR 0051): `ridge_price_fund` supera a `low_vol_60` con Holm (α familiar 0,05, 2 contrastes, p del bootstrap por bloques) "
        "**y** diferencia de RankIC > 0 **y** diferencia neta de costes > 0 (conjunto común, escenario `mid`, régimen `today`).",
        "",
        "| horizonte | diferencia RankIC (submuestras) | p bootstrap | p Holm | p deflactado (Bonferroni por hashes) | hashes en el horizonte | diferencia neta anual (today/mid) | MDE | Holm rechaza | cumple |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i in items:
        out.append(
            f"| h{i['horizon']} | {_f(i['diff'])} | {_f(i['p_boot'])} | {_f(i['p_holm'])} | {_f(i['p_deflated'])} | {i['trials']} | "
            f"{_pct(i['net_diff'])} | {_f(i['mde'])} | {'sí' if i['holm_rejects'] else 'no'} | {'sí' if i['meets'] else 'no'} |"
        )
    out += [
        "",
        "La columna deflactada **no** es el criterio de éxito (exigirla lo haría imposible con este MDE); se muestra para que el lector vea cuánto se diluye.",
        "",
    ]
    for h, run in sorted(runs.items()):
        m, res = run["meta"], run["results"]
        out += [
            f"## h{h}",
            "",
            f"Dataset `{m['dataset_hash'][:16]}`, interim de precios `{m['interim_hash']}`, fundamentales `{m['fundamentals']['fundamentals_interim_hash']}`, "
            f"commit `{m['git_commit']}`. Folds {m['n_folds']}, N_eff por fold {[round(x) for x in m['n_eff_by_fold']]}, filas de test agrupadas {m['n_test_rows']}. "
            f"Hashes gastados en este horizonte tras el run: {m['trials_at_horizon_after_run']} de {m['trial_cap']} (nuevos en FS-5: {m['new_hashes_spent']}).",
            "",
            "### RankIC frente a `y_cs` (submuestras no solapadas)",
            "",
            "| señal | fechas | RankIC medio | IC 95 % | p principal | MDE | etiqueta | permutación p |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for s, r in res["signals"].items():
            sub, perm = r.get("subsample", {}), r.get("permutation", {})
            out.append(
                f"| {s} | {r.get('n_dates', '')} | {_f(sub.get('mean_ic'))} | [{_f(sub.get('ci_low'))}, {_f(sub.get('ci_high'))}] | "
                f"{_f(sub.get('p_primary'))} | {_f(r.get('mde'))} | {r.get('label', '')} | {_f(perm.get('p_sub_median'))} |"
            )
        out += [
            "",
            "### Contrastes (diferencia de RankIC)",
            "",
            "| contraste | rol | fechas | diferencia (submuestras) | IC 95 % | p principal | p bootstrap | MDE | etiqueta |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for k, r in res["contrasts"].items():
            sub, bo = r.get("subsample", {}), r.get("bootstrap", {})
            out.append(
                f"| {k} | {r['role']} | {r.get('n_dates', '')} | {_f(sub.get('mean_ic'))} | [{_f(sub.get('ci_low'))}, {_f(sub.get('ci_high'))}] | "
                f"{_f(sub.get('p_primary'))} | {_f(bo.get('p'))} | {_f(r.get('mde'))} | {r.get('label', '')} |"
            )
        net = res["net"]
        out += [
            "",
            f"### Cartera larga (tercil alto) neta, conjunto común de {net['common_rows']} filas, {net['n_periods']} rebalanceos mensuales (supuestos de coste)",
            "",
            "| señal | retorno bruto anual | neto anual today/mid | neto anual epoch/mid | dif. con baja vol. (today/mid) [IC 95 %] | R² del exceso explicado por baja vol. | beta | alfa residual anual |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for s, e in net["signals"].items():
            d = e["today/mid"]["diff_bootstrap"]
            ex = e.get("excess_vs_lowvol") or {}
            out.append(
                f"| {s} | {_pct(e['gross_ann_return'])} | {_pct(e['today/mid']['ann_return'])} | {_pct(e['epoch/mid']['ann_return'])} | "
                f"{_pct(e['today/mid']['ann_diff_vs_reference'])} [{_pct(d.get('ci_low'))}; {_pct(d.get('ci_high'))}] | {_f(ex.get('r2'), 2) if ex else '—'} | "
                f"{_f(ex.get('beta'), 2) if ex else '—'} | {_pct(ex.get('alpha_monthly', float('nan')) * 12) if ex else '—'} |"
            )
        out += [
            "### Fracción imputada por fold (`ridge_price_fund`; mediana del train, ADR 0058)",
            "",
            "Nulo del rango transversal que el imputador rellena con la mediana del train de cada fold. "
            "Las cinco ratios no comunes son `not_applicable` para las financieras (10 empresas).",
            "",
            "| columna | train, media entre folds | train, máx. | test, media | test, mín.-máx. |",
            "|---|---|---|---|---|",
        ]
        for c, iv in res["imputation_summary"]["ridge_price_fund"].items():
            if c.startswith(tuple(FUND_PREFIXES)):
                out.append(
                    f"| {c} | {_pct(iv['train_mean'])} | {_pct(iv['train_max'])} | {_pct(iv['test_mean'])} | {_pct(iv['test_min'])} a {_pct(iv['test_max'])} |"
                )
        out.append("")
    out += [
        "## Qué no se puede concluir",
        "",
        "- El MDE de este diseño (h90 ≈ 0,12; h365 ≈ 0,26 en el IBEX, ADR 0037) supera el efecto de interés 0,05: un resultado nulo no prueba ausencia de señal y uno positivo no es evidencia sin confirmación hacia delante.",
        "- Los dos horizontes comparten ciclo y datos; las 16 features de `ridge_price_fund` frente a N_eff ≈ 13 a h365 exigen leer diferencias pequeñas con cautela.",
        "- Los fundamentales proceden de la CNMV (semestrales, `available_at` real donde existe); la cobertura y los valores imputados se informan en `imputation_share.csv` de cada run.",
        "- El sesgo de supervivencia residual (empresas salidas sin precios) y la exclusión de nombres sin etiqueta inflan carteras y RankIC.",
        "",
    ]
    return "\n".join(out), {"family": items, "verdict": v}


def write(runs: dict[int, dict[str, Any]], block: dict[str, Any], out_dir: Path) -> str:
    text, diag = render(runs, block)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "informe.md").write_text(text, encoding="utf8")
    (out_dir / "diagnosticos.json").write_text(
        json.dumps(diag, indent=2, sort_keys=True, default=str), encoding="utf8"
    )
    return str(diag["verdict"])
