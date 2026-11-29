"""Inferencia estadística de las métricas (CV-7; ADR 0019, 0022).

Orden de los contrastes:

1. **Principal (ADR 0022):** submuestras de etiquetas no solapadas, una por desfase inicial. Cada
   submuestra da una t sobre su RankIC medio; se reportan la media entre desfases, la dispersión
   entre desfases y la mediana de los p. Es el único contraste que decide la etiqueta.
2. **Permutación real:** se baraja ``y_cs`` entre nombres dentro de cada fecha
   (``evaluation/permutation.py``). Secundario; ver su límite con fechas solapadas.
3. **Bootstrap por bloques:** bloques móviles de al menos ``N`` días naturales sobre todas las
   fechas. Secundario, con intervalo percentil.

No se implementa HAC / Diebold-Mariano con la corrección de Harvey, Leybourne y Newbold: el detalle
de la segunda corrección no está verificado con el artículo (ADR 0022) y no hace falta en el corte
vertical.

Etiqueta por MDE (ADR 0019): "señal detectada" si el contraste principal rechaza con media
positiva; si no, "sin señal con potencia suficiente" cuando MDE <= efecto de interés y "no
concluyente" en otro caso. Con MDE > efecto, además, ``design_inconclusive`` (el "no concluyente
por diseño" del ADR 0037). Una señal significativa de signo contrario no se etiqueta como
detectada: queda "no concluyente" con ``significant_negative`` a ``True`` para revisarla.

Alarma de fuga: un RankIC medio por encima de ``max_plausible_ic`` se marca como sospechoso. El
umbral 0,30 es una heurística de ingeniería (no verificada con literatura ni pre-registrada): un
RankIC así en acciones individuales a 90 días casi siempre indica información futura en la señal.
Es una red de seguridad de la evaluación, no sustituye a los tests de fuga de ``transform/``.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import polars as pl

from stockpredictor.evaluation import metrics, power
from stockpredictor.evaluation.permutation import permutation_test
from stockpredictor.evaluation.windows import date_days

SURVIVORSHIP_TAG = "con sesgo de supervivencia"
DESIGN_TAG = "no concluyente por diseño"
LABEL_DETECTED = "señal detectada"
LABEL_NO_SIGNAL = "sin señal con potencia suficiente"
LABEL_INCONCLUSIVE = "no concluyente"
DEFAULT_MAX_PLAUSIBLE_IC = 0.30
DEFAULT_SEED = 20261129


def result_label(
    mean_ic: float, p_primary: float, mde: float, effect: float, alpha: float = 0.05
) -> str:
    """Etiqueta del ADR 0019 a partir del contraste principal y el MDE."""
    if math.isfinite(p_primary) and p_primary < alpha and mean_ic > 0:
        return LABEL_DETECTED
    if math.isfinite(mde) and mde <= effect:
        return LABEL_NO_SIGNAL
    return LABEL_INCONCLUSIVE


def subsample_test(ic: pl.DataFrame, horizon_days: int, alpha: float = 0.05) -> dict[str, float]:
    """Contraste principal: t por submuestra disjunta, agregada entre desfases.

    ``p_primary`` es la mediana entre desfases del p bilateral de cada submuestra, y el intervalo
    es ``media ± t_crit * se_medio`` con los g.l. de la submuestra mediana. Solo cuentan
    submuestras con al menos 3 fechas.
    """
    from scipy import stats

    sub = power.subsample_stats(ic, horizon_days).filter(pl.col("n") >= 3)
    if sub.is_empty():
        return {"n_offsets": 0}
    p = [
        metrics.t_pvalue(float(t), int(n) - 1)
        for t, n in zip(sub["t"].to_list(), sub["n"].to_list(), strict=True)
    ]
    n_med = float(sub["n"].median())  # type: ignore[arg-type]
    mean = float(sub["mean"].mean())  # type: ignore[arg-type]
    se = float(sub["se"].mean())  # type: ignore[arg-type]
    tcrit = float(stats.t.ppf(1 - alpha / 2, max(int(round(n_med)) - 1, 1)))
    means = sub["mean"].to_numpy()
    return {
        "n_offsets": sub.height,
        "n_eff": n_med,
        "mean_ic": mean,
        "offset_min": float(means.min()),
        "offset_max": float(means.max()),
        "offset_sd": float(means.std(ddof=1)) if len(means) > 1 else float("nan"),
        "se": se,
        "ci_low": mean - tcrit * se,
        "ci_high": mean + tcrit * se,
        "t_median": float(sub["t"].median()),  # type: ignore[arg-type]
        "p_primary": float(np.nanmedian(p)),
        "p_min": float(np.nanmin(p)),
        "share_p_lt_alpha": float(np.mean(np.array(p) < alpha)),
        "mde_t": float(sub["mde_t"].mean()),  # type: ignore[arg-type]
    }


def block_length(dates: pl.Series, horizon_days: int) -> int:
    """Longitud de bloque en observaciones para cubrir al menos ``horizon_days`` días."""
    days = date_days(dates.sort())
    if len(days) < 2:
        return 1
    gap = float(np.median(np.diff(days)))
    return max(1, math.ceil(horizon_days / max(gap, 1.0)))


def block_indices(n: int, length: int, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    """Índices de bootstrap por bloques móviles: matriz ``(n_boot, n)``."""
    length = min(length, n)
    n_blocks = math.ceil(n / length)
    starts = rng.integers(0, n - length + 1, size=(n_boot, n_blocks))
    idx = (starts[:, :, None] + np.arange(length)[None, None, :]).reshape(n_boot, -1)
    return idx[:, :n]


def block_bootstrap(
    values: np.ndarray,
    length: int,
    stat: Callable[[np.ndarray], float] = np.mean,
    n_boot: int = 2000,
    seed: int = DEFAULT_SEED,
    alpha: float = 0.05,
) -> dict[str, float]:
    """Bootstrap por bloques móviles de ``stat``: intervalo percentil y p bilateral centrado.

    El p compara ``|stat* - stat|`` con ``|stat|`` (hipótesis nula: valor cero), con la
    corrección ``(1 + k) / (B + 1)``.
    """
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return {"n": len(x)}
    rng = np.random.default_rng(seed)
    idx = block_indices(len(x), length, n_boot, rng)
    obs = float(stat(x))
    boot = np.array([stat(x[i]) for i in idx])
    k = int(np.sum(np.abs(boot - boot.mean()) >= abs(obs) - 1e-12))
    return {
        "n": len(x),
        "block_length": min(length, len(x)),
        "stat": obs,
        "ci_low": float(np.quantile(boot, alpha / 2)),
        "ci_high": float(np.quantile(boot, 1 - alpha / 2)),
        "p": float((1 + k) / (n_boot + 1)),
    }


def evaluate_signal(
    panel: pl.DataFrame,
    signal: str,
    horizon_days: int,
    *,
    effect: float,
    min_names: int,
    survivorship_bias: bool,
    n_perm: int = 1000,
    n_boot: int = 2000,
    seed: int = DEFAULT_SEED,
    alpha: float = 0.05,
    max_plausible_ic: float = DEFAULT_MAX_PLAUSIBLE_IC,
) -> dict[str, object]:
    """Evaluación completa de una señal o predicción transversal contra ``y_cs``.

    ``survivorship_bias`` es obligatorio y explícito: ``True`` mientras el universo tenga sesgo
    (regla 3 del proyecto) añade la etiqueta "con sesgo de supervivencia" a ``tags``.
    El panel necesita ``date``, ``y_cs``, ``signal``, ``entry_date`` y ``label_end_date``.
    """
    ic = metrics.rank_ic_by_date(panel, signal, min_names)
    if ic.height < 3:
        return {"signal": signal, "n_dates": ic.height, "label": LABEL_INCONCLUSIVE, "tags": []}
    sub = subsample_test(ic, horizon_days, alpha)
    boot = block_bootstrap(
        ic["ic"].to_numpy(), block_length(ic["date"], horizon_days), n_boot=n_boot, seed=seed
    )
    perm = permutation_test(panel, signal, horizon_days, min_names, n_perm=n_perm, seed=seed)
    mean = float(sub.get("mean_ic", float("nan")))
    p_primary = float(sub.get("p_primary", float("nan")))
    mde = float(sub.get("mde_t", float("nan")))
    label = result_label(mean, p_primary, mde, effect, alpha)
    design_inconclusive = not (math.isfinite(mde) and mde <= effect)
    tags = [SURVIVORSHIP_TAG] if survivorship_bias else []
    if design_inconclusive:
        tags.append(DESIGN_TAG)
    return {
        "signal": signal,
        "horizon_days": horizon_days,
        "n_dates": ic.height,
        "mean_ic_all_dates": metrics.mean_ic(ic),
        "subsample": sub,
        "bootstrap": boot,
        "permutation": perm,
        "mde": mde,
        "effect": effect,
        "label": label,
        "design_inconclusive": design_inconclusive,
        "significant_negative": bool(math.isfinite(p_primary) and p_primary < alpha and mean < 0),
        "leak_alarm": bool(math.isfinite(mean) and mean > max_plausible_ic),
        "tags": tags,
    }


def evaluate_forecast(
    panel: pl.DataFrame,
    pred: str,
    benchmark: str,
    horizon_days: int,
    *,
    target: str = "y",
    n_boot: int = 2000,
    seed: int = DEFAULT_SEED,
    alpha: float = 0.05,
) -> dict[str, float]:
    """RMSE, MAE y R² fuera de muestra frente a ``benchmark``, con bootstrap por bloques de fechas.

    El remuestreo es sobre fechas (bloques de al menos ``horizon_days`` días): el error de cada
    fecha se resume en sus sumas de cuadrados y valores absolutos, y los estadísticos se
    recomponen por réplica. Las etiquetas solapan, así que el intervalo es orientativo y se
    lee junto con N_eff.
    """
    df = panel.filter(
        pl.col(target).is_finite() & pl.col(pred).is_finite() & pl.col(benchmark).is_finite()
    )
    if df.is_empty():
        return {"n_rows": 0}
    per = (
        df.with_columns(_e=pl.col(target) - pl.col(pred), _b=pl.col(target) - pl.col(benchmark))
        .group_by("date")
        .agg(
            n=pl.len(),
            sse=(pl.col("_e") ** 2).sum(),
            sae=pl.col("_e").abs().sum(),
            sse_b=(pl.col("_b") ** 2).sum(),
        )
        .sort("date")
    )
    n = per["n"].to_numpy().astype(float)
    sse, sae, sse_b = (per[c].to_numpy().astype(float) for c in ("sse", "sae", "sse_b"))

    def stats_of(i: np.ndarray) -> tuple[float, float, float]:
        tot = n[i].sum()
        r2 = 1.0 - sse[i].sum() / sse_b[i].sum() if sse_b[i].sum() > 0 else float("nan")
        return math.sqrt(sse[i].sum() / tot), sae[i].sum() / tot, r2

    allv = stats_of(np.arange(per.height))
    rng = np.random.default_rng(seed)
    idx = block_indices(per.height, block_length(per["date"], horizon_days), n_boot, rng)
    boot = np.array([stats_of(i) for i in idx])
    lo, hi = np.nanquantile(boot, [alpha / 2, 1 - alpha / 2], axis=0)
    out: dict[str, float] = {"n_rows": float(n.sum()), "n_dates": float(per.height)}
    for j, name in enumerate(("rmse", "mae", "r2_oos")):
        out[name] = float(allv[j])
        out[f"{name}_ci_low"] = float(lo[j])
        out[f"{name}_ci_high"] = float(hi[j])
    return out
