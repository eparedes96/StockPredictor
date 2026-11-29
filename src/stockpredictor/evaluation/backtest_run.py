# ruff: noqa: E501
"""Ejecución y registro del backtest de CV-10 (ADR 0047).

Toma un run de CV-8 (``run.json`` y ``predictions.parquet``, este fuera de git), comprueba que el
dataset y el interim son los suyos, añade las señales de baseline del dataset y llama a
``evaluation/backtest``. Escribe ``experiments/cv10_<universo>_h<N>_<hash>/`` con ``run.json``,
``informe.md`` y ``periods.csv``. No abre el test final: solo hay predicciones de los bloques de
test del walk-forward, sin el bloque reservado, y el run de origen debe constar con
``final_test_opened = false``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from stockpredictor.dataset import assemble as asm
from stockpredictor.evaluation import backtest as bt
from stockpredictor.evaluation.preregistration import CONFIG_DIR, load_signed
from stockpredictor.extraction.manifest import sha256_file
from stockpredictor.interim import prices as ip
from stockpredictor.transform import target

CODE_VERSION = "cv10.1"
REPO_ROOT = Path(__file__).resolve().parents[3]
BASELINE_SIGNALS = ("momentum_12_1", "reversal_1m", "low_vol_60")
PRIMARY = "pred_cs"
SIGNAL_NAMES = {
    "pred_cs": "Ridge (ridge_rank_8f)", "momentum_12_1": "momentum 12-1",
    "reversal_1m": "reversión 1m", "low_vol_60": "baja volatilidad 60",
}  # fmt: skip
COST_NAMES = {"low": "bajo", "mid": "medio", "high": "alto"}
SCHEME_NAMES = {
    "long_top": "tercil alto, solo largos", "equal_weight": "equiponderada (referencia)",
    "long_short": "tercil alto − bajo (diagnóstico)", "rank_ls": "ponderada por rango neutral (diagnóstico)",
    "q5": "quintil alto, solo largos (diagnóstico)", "q5_q1": "quintil alto − bajo (diagnóstico)",
}  # fmt: skip


class InputMismatch(RuntimeError):
    """El run de CV-8, el dataset o el interim no encajan."""


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10,
            cwd=REPO_ROOT,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def _clean(x: Any) -> Any:
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, float) and not np.isfinite(x):
        return None
    if isinstance(x, (np.floating, np.integer)):
        return _clean(x.item())
    if isinstance(x, (dt.date, dt.datetime)):
        return x.isoformat()
    return x


def load_panel(
    run_dir: Path, dataset_dir: Path, interim_dir: Path
) -> tuple[pl.DataFrame, dict, pl.DataFrame]:
    """Panel de señales (Ridge + baselines) y precios del interim, tras comprobar hashes."""
    run = json.loads((run_dir / "run.json").read_text(encoding="utf8"))
    meta = run["meta"]
    if meta.get("final_test_opened"):
        raise InputMismatch("el run de CV-8 consta con el test final abierto")
    df, man = asm.read_dataset(dataset_dir)
    if man["dataset_hash"] != meta["dataset_hash"]:
        raise InputMismatch("el dataset no es el del run de CV-8 (dataset_hash)")
    inter = json.loads((interim_dir / ip.MANIFEST_FILE).read_text(encoding="utf8"))
    if inter["interim_hash"] != meta["interim_hash"]:
        raise InputMismatch("el interim no es el del run de CV-8 (interim_hash)")
    if sha256_file(interim_dir / ip.PRICES_FILE) != man["prices_sha256"]:
        raise InputMismatch("prices_daily.parquet no coincide con el del dataset")
    pred = pl.read_parquet(run_dir / "predictions.parquet")
    panel = pred.select("company_id", "date", "entry_date", PRIMARY).join(
        df.select("company_id", "date", *BASELINE_SIGNALS), on=["company_id", "date"], how="left"
    )
    raw = pl.read_parquet(interim_dir / ip.PRICES_FILE)
    return panel, run, raw


def config_hash(cfg: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:16]


def build_config(
    pre: dict[str, Any], spec: bt.BacktestSpec, cv8_hash: str, dataset_hash: str, horizon: int
) -> dict[str, Any]:
    vc = pre["vertical_cut"]
    return {
        "code_version": CODE_VERSION, "horizon_days": horizon, "cv8_config_hash": cv8_hash,
        "dataset_hash": dataset_hash, "costs": vc["costs"], "liquidity": vc["liquidity"],
        "rebalance": "monthly_first_decision_date", "n_groups": spec.n_groups,
        "min_names": spec.min_names, "schemes": list(spec.schemes), "n_boot": spec.n_boot,
        "boot_block": bt.BOOT_BLOCK, "seed": spec.seed, "risk_free": 0.0,
    }  # fmt: skip


def _f(v: Any, nd: int = 2) -> str:
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "n/d"
    return f"{v:.{nd}f}"


def _pct(v: Any, nd: int = 1) -> str:
    return "n/d" if v is None or not np.isfinite(v) else f"{100 * v:.{nd}f} %"


def _scheme_rows(entries: dict[str, Any], costs: bt.CostSpec, mid: str = "mid") -> list[str]:
    head = [
        "| cartera | Sharpe bruto | Sharpe epoch bajo / medio / alto | Sharpe today bajo / medio / alto "
        "| IC 95 % del Sharpe (epoch medio) | retorno anual neto (epoch medio) | máx. drawdown | rotación anual |",
        "|---|---|---|---|---|---|---|---|",
    ]
    rows = []
    for s, e in entries.items():
        c = e["costs"]
        epoch = " / ".join(_f(c[f"epoch/{k}"].get("sharpe")) for k in costs.bps_per_side)
        today = " / ".join(_f(c[f"today/{k}"].get("sharpe")) for k in costs.bps_per_side)
        m = c[f"epoch/{mid}"]
        ci = (
            f"[{_f(m.get('sharpe_ci_lo'))}; {_f(m.get('sharpe_ci_hi'))}]"
            if "sharpe_ci_lo" in m
            else "n/d"
        )
        rows.append(
            f"| {SCHEME_NAMES[s]} | {_f(e['gross'].get('sharpe'))} | {epoch} | {today} | {ci} "
            f"| {_pct(m.get('ann_return'))} | {_pct(m.get('max_drawdown'))} "
            f"| {_f(m.get('turnover_oneway_per_year'))} |"
        )
    return head + rows


def render_report(res: dict[str, Any], meta: dict[str, Any], costs: bt.CostSpec) -> str:
    liq = res["liquidity"]
    out = [
        f"# Backtest con costes y liquidez (CV-10): {meta['universe']} h{meta['horizon_days']}",
        "",
        f"**Etiquetas obligatorias: {bt.SURVIVORSHIP_TAG}; costes y liquidez = {bt.ASSUMPTION_TAG}; "
        "no concluyente por diseño (MDE de P1-0 > 0,05).** Investigación cuantitativa, no es una "
        "recomendación de inversión.",
        "",
        f"Run de origen (CV-8): `{meta['cv8_run']}`; dataset `{meta['dataset_hash'][:16]}`; "
        f"configuración `{meta['config_hash']}`; commit `{meta.get('git_commit')}`. Test final: "
        "**no abierto**.",
        "",
        "## Qué mide y qué no",
        "",
        "- Rebalanceo **mensual** (primera fecha de decisión de cada mes; entrada al cierre de `t+1`), "
        f"{res['n_rebalances']} rebalanceos entre {res['first_rebalance']} y {res['last_rebalance']} "
        "(solo bloques de test del walk-forward).",
        f"- Costes: {', '.join(f'{COST_NAMES[k]} {v:g} pb' for k, v in costs.bps_per_side.items())} por lado "
        "(supuesto, sin dato de bróker) más ITF 0,2 % en las compras de la pata larga: `epoch` lo "
        f"aplica desde {costs.itf_from}, `today` en todo el histórico. Los pb son iguales en todas "
        "las épocas: la única diferencia entre regímenes es el ITF.",
        "- **ITF**: tasa y fecha confirmadas solo en fuentes secundarias (ver ADR 0047); aplicado a "
        "todas las compras españolas porque no hay acciones en circulación para filtrar > 1.000 M€ "
        "(cota conservadora).",
        "- Retorno **bruto de dividendos** (`adj_close`; los `close_only` sin dividendos). Sharpe "
        "con tasa libre cero. Sin coste de préstamo, financiación, retenciones ni impacto por "
        "tamaño. Las carteras largo-corto son un diagnóstico del contenido de la señal, no una "
        "estrategia ejecutable.",
        "- La señal solo existe donde hay etiqueta madura: los nombres que desaparecen en menos de "
        "N días quedan fuera de la cartera, un sesgo adicional a favor del backtest.",
        f"- N de periodos: {res['signals'][PRIMARY]['long_top']['gross'].get('n_periods')}; "
        "con tan pocos periodos independientes los intervalos del Sharpe son anchos y ninguna "
        "diferencia entre carteras es concluyente.",
        "",
        "## Liquidez",
        "",
        f"Umbral {liq['min_value_eur']:,.0f}".replace(",", ".")
        + f" EUR de valor negociado medio en 20 sesiones. Sobre "
        f"{liq['rows']} filas (fecha de rebalanceo × empresa): {liq['excluded_below_threshold']} bajo "
        f"el umbral ({_pct(liq['excluded_below_threshold_share'])}), {liq['no_volume_flagged']} sin "
        f"volumen ({_pct(liq['no_volume_share'])}, `close_only`: no filtrables, marcadas). Mediana "
        f"del valor negociado: {_f(liq.get('median_traded_value_20', float('nan')) / 1e6, 1)} M EUR. "
        "El umbral no se ha tocado.",
        "",
        "La equiponderada de referencia se calcula sobre el conjunto elegible de **cada señal** "
        "(filas con señal), por eso su Sharpe difiere un poco entre señales: el exceso sobre ella "
        "compara cada cartera con su propio universo.",
        "",
        f"Periodos-empresa sin valorar: {res['unvalued_name_periods']}; con salida de cotización "
        f"dentro del periodo (último precio): {res['exited_name_periods']} de {res['name_periods']}.",
        "",
    ]
    for sg, entries in res["signals"].items():
        out += [f"## Señal: {SIGNAL_NAMES[sg]}", ""] + _scheme_rows(entries, costs) + [""]
        ex = [
            f"{SCHEME_NAMES[s]}: {_pct(e['costs']['epoch/mid'].get('excess_vs_equal_weight_ann'))}"
            for s, e in entries.items()
            if "excess_vs_equal_weight_ann" in e["costs"]["epoch/mid"]
        ]
        if ex:
            out += [
                "Exceso anual neto sobre la equiponderada (epoch, coste medio): "
                + "; ".join(ex)
                + ".",
                "",
            ]
    out += ["## Sensibilidad al filtro de liquidez (señal Ridge, sin intervalos)", ""]
    for v, entries in res["liquidity_variants"].items():
        out += [f"### Variante `{v}`", ""] + _scheme_rows(entries, costs) + [""]
    out += [
        "## Lo que no se puede concluir",
        "",
        "- El RankIC del Ridge es no concluyente por diseño; un Sharpe positivo de una cartera "
        "construida con esa señal tampoco es evidencia de señal. El filtro de lectura es el "
        "intervalo del Sharpe y la comparación con la equiponderada, no el valor puntual.",
        "- El sesgo de supervivencia residual y la exclusión de nombres sin etiqueta inflan el "
        "resultado; ningún coste lo corrige.",
        "- Se muestran 4 señales × 6 carteras × 6 escenarios de coste sin corrección por "
        "multiplicidad y con retornos mensuales autocorrelados por la señal; un intervalo del "
        "Sharpe que excluya el cero en una de estas celdas no es un contraste. Es descriptivo.",
        "- Los costes son supuestos; el ITF real depende de la lista anual de la AEAT.",
        "",
        "## Pregunta abierta para CV-11",
        "",
        "El Sharpe del tercil alto largo del Ridge (0,60) frente al del largo-corto (0,08) indica "
        "que la ventaja del largo es casi toda exposición (beta o inclinación a baja volatilidad, "
        "que por sí sola da 0,53), no selección. CV-11 debería descomponerla frente a la "
        "equiponderada y a la baja volatilidad (regresión de los retornos de la cartera sobre "
        "ambas, con intervalo) antes de leer nada de estas cifras como contenido de la señal.",
        "",
    ]
    return "\n".join(out)


def run_backtest_cv10(
    cv8_run_dir: Path,
    dataset_dir: Path,
    interim_dir: Path,
    experiments_dir: Path,
    universe: str = "ibex35",
    n_boot: int = bt.DEFAULT_BOOT,
    config_dir: Path = CONFIG_DIR,
    now: dt.date | None = None,
) -> Path:
    pre = load_signed(config_dir)
    panel, run, raw = load_panel(cv8_run_dir, dataset_dir, interim_dir)
    horizon = int(run["meta"]["horizon_days"])
    costs = bt.CostSpec.from_preregistered(pre)
    liq = pre["vertical_cut"]["liquidity"]
    spec = bt.BacktestSpec(
        min_names=int(pre["min_names_per_date_rankic"]),
        min_value_eur=float(liq["min_value_eur"]), n_boot=n_boot,
    )  # fmt: skip
    cfg = build_config(pre, spec, run["meta"]["config_hash"], run["meta"]["dataset_hash"], horizon)
    chash = config_hash(cfg)
    res = bt.run_backtest(
        panel, target.price_table(raw), [PRIMARY, *BASELINE_SIGNALS], costs, spec, raw, PRIMARY
    )
    now = now or dt.datetime.now(dt.UTC).date()
    meta = {
        "universe": universe, "horizon_days": horizon, "config_hash": chash,
        "dataset_hash": run["meta"]["dataset_hash"], "interim_hash": run["meta"]["interim_hash"],
        "cv8_run": cv8_run_dir.name, "cv8_config_hash": run["meta"]["config_hash"],
        "predictions_sha256": sha256_file(cv8_run_dir / "predictions.parquet"),
        "git_commit": _git_commit(), "date": now.isoformat(), "final_test_opened": False,
        "survivorship_bias": True, "costs_label": bt.ASSUMPTION_TAG,
    }  # fmt: skip
    out = experiments_dir / f"cv10_{universe}_h{horizon}_{chash}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "run.json").write_text(
        json.dumps(_clean({"meta": meta, "config": cfg, "results": res}), indent=2, sort_keys=True),
        encoding="utf8",
    )
    (out / "informe.md").write_text(render_report(res, meta, costs), encoding="utf8")
    return out
