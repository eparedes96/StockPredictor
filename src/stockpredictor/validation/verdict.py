"""L5: aptitud del paquete y veredicto por perfil y uso (ADR 0062).

APTO, APTO CON ETIQUETA (permite resultados definitivos si las etiquetas viajan en cada métrica e
informe), EXPLORATORIO (4 a 9 ventanas disjuntas, ADR 0007) y NO APTO. N_eff y MDE se informan
pero no bloquean (ADR 0019). Las ventanas se estiman por fórmula con las fechas del paquete: el
cálculo oficial con etiquetas es de P1-0.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl
import yaml

from stockpredictor.quality import input_spec as sp
from stockpredictor.validation.findings import ERROR, WARNING, Finding, Report

VALIDATOR_VERSION = "1"
APTO, CON_ETIQUETA, EXPLORATORIO, NO_APTO = "APTO", "APTO_CON_ETIQUETA", "EXPLORATORIO", "NO_APTO"
EXIT_CODE = {APTO: 0, CON_ETIQUETA: 1, EXPLORATORIO: 1, NO_APTO: 2}
NOT_CHECKABLE = (
    "Que available_at sea la fecha real de publicación (solo se detectan inconsistencias).",
    "Que la composición del índice esté completa (solo se ve lo que falta respecto a los precios).",
    "Que close_raw sea el cierre real sin ajustar (solo con puntos de verificación).",
    "Que los precios ajustados no incorporen información posterior a cada fecha.",
    "Que el recuento de acciones sea el vigente: entre informes no se ven ampliaciones, scrip ni "
    "recompras, y las acciones emitidas no netean autocartera (solo con puntos de verificación).",
)
CONFIG_DIR = sp.CONFIG_DIR
PRICE_WARN_LABELS = {
    "PRICE_JUMP_UNEXPLAINED",
    "PRICES_GAPS",
    "PRICE_RATIO_STEP_NO_EVENT",
    "PRICE_FLAT_RUN",
}


@dataclass
class Verdict:
    use: str
    profile_requested: str
    profile_achieved: str | None
    status: str
    blocking: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    horizons: dict[str, dict[str, Any]] = field(default_factory=dict)
    tables: dict[str, str] = field(default_factory=dict)
    profiles: dict[str, str] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    package_hash: str = ""
    thresholds_hash: str = ""
    validator_version: str = VALIDATOR_VERSION
    contract_version: str = sp.INPUT_SCHEMA_VERSION
    reference_date: str | None = None
    not_checkable: tuple[str, ...] = NOT_CHECKABLE

    def to_json(self) -> str:
        d = {k: v for k, v in self.__dict__.items()}
        d["not_checkable"] = list(self.not_checkable)
        return json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n"

    @property
    def exit_code(self) -> int:
        return EXIT_CODE[self.status]


def _lt(label: str, value: float, limit: float, digits: int = 2) -> str:
    return f"{label} {float(value):.{digits}f} < {limit}"


def _dmin(s: pl.Series) -> dt.date:
    v = s.min()
    assert isinstance(v, dt.date)
    return v


def _dmax(s: pl.Series) -> dt.date:
    v = s.max()
    assert isinstance(v, dt.date)
    return v


def thresholds_hash(th: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(th, sort_keys=True, default=str).encode()).hexdigest()[:16]


def confirmatory_horizons(config_dir: Path = CONFIG_DIR) -> list[int]:
    cfg = yaml.safe_load((config_dir / "horizons.yaml").read_text(encoding="utf8"))
    return sorted(int(n) for n, h in cfg["horizons"].items() if h.get("role") == "confirmatory")


def disjoint_windows(first: dt.date, last: dt.date, n_days: int, th: dict[str, Any]) -> int:
    """Ventanas disjuntas de ``n_days`` fuera de muestra (train mínimo, purga y reserva)."""
    start = first + dt.timedelta(days=round(365.25 * float(th["min_train_years"])) + n_days + 7)
    end = last - dt.timedelta(days=round(365.25 * float(th["final_test_years"])))
    return max(0, (end - start).days // n_days)


def window_label(n: int, th: dict[str, Any]) -> str:
    if n >= int(th["viable_min_windows"]):
        return "viable"
    if n >= int(th["exploratory_min_windows"]):
        return "exploratorio"
    return "no_evaluable"


def _price_quality(px: pl.DataFrame, th: dict[str, Any]) -> dict[str, Any]:
    per = px.group_by("company_id").agg(
        pl.col("adj_close").is_null().mean().alias("null_share"), pl.len().alias("n")
    )
    vol = px.select(pl.col("volume").is_not_null().mean()).item()
    return {
        "share_members_null_adj_close_high": float(
            per.filter(
                pl.col("null_share") > float(th["max_null_adj_close_share_per_member"])
            ).height
            / max(per.height, 1)
        ),
        "volume_non_null_share": float(vol or 0.0),
    }


def _fundamentals_fitness(
    fund: pl.DataFrame, mem: pl.DataFrame, px: pl.DataFrame, th: dict[str, Any], as_of: dt.date
) -> dict[str, Any]:
    first = fund.filter(pl.col("version") == 0).unique(["company_id", "scope", "period_end"])
    real = first.filter(~pl.col("available_at_estimated"))
    years = (
        (_dmax(real["available_at"]) - _dmin(real["available_at"])).days / 365.25
        if real.height
        else 0.0
    )
    share_real = real.height / first.height if first.height else 0.0
    # cobertura: miembros activos, fechas mensuales, informe de antigüedad <= max_staleness
    lo = _dmin(first["available_at"]) if first.height else None
    cov = 0.0
    if lo is not None:
        grid = (
            px.filter(pl.col("date") >= lo)
            .select(pl.col("date").dt.truncate("1mo").alias("m"), "date")
            .group_by("m")
            .agg(pl.col("date").max().alias("date"))
            .select("date")
            .sort("date")
        )
        m = mem.with_columns(pl.col("valid_to").fill_null(as_of))
        act = (
            grid.join(m.select("company_id", "valid_from", "valid_to"), how="cross")
            .filter(
                (pl.col("date") >= pl.col("valid_from")) & (pl.col("date") <= pl.col("valid_to"))
            )
            .select("company_id", "date")
            .sort("company_id", "date")
        )
        last = first.select("company_id", pl.col("available_at").alias("av")).sort(
            "company_id", "av"
        )
        j = act.join_asof(
            last,
            left_on="date",
            right_on="av",
            by="company_id",
            strategy="backward",
            check_sortedness=False,
        )
        ok = j.filter(
            pl.col("av").is_not_null()
            & ((pl.col("date") - pl.col("av")).dt.total_days() <= int(th["max_staleness_days"]))
        ).height
        cov = ok / j.height if j.height else 0.0
    return {
        "years_fundamentals_real": float(years),
        "share_real_available_at": float(share_real),
        "fundamentals_member_date_coverage": float(cov),
    }


def _shares_coverage(
    sh: pl.DataFrame, mem: pl.DataFrame, px: pl.DataFrame, th: dict[str, Any], as_of: dt.date
) -> float:
    """Fracción de miembro-fecha (mensual) con un recuento de acciones de antigüedad máxima."""
    if sh.height == 0:
        return 0.0
    lo = _dmin(sh["available_at"])
    grid = (
        px.filter(pl.col("date") >= lo)
        .select(pl.col("date").dt.truncate("1mo").alias("m"), "date")
        .group_by("m")
        .agg(pl.col("date").max().alias("date"))
        .select("date")
        .sort("date")
    )
    m = mem.with_columns(pl.col("valid_to").fill_null(as_of))
    act = (
        grid.join(m.select("company_id", "valid_from", "valid_to"), how="cross")
        .filter((pl.col("date") >= pl.col("valid_from")) & (pl.col("date") <= pl.col("valid_to")))
        .select("company_id", "date")
        .sort("company_id", "date")
    )
    last = sh.select("company_id", pl.col("available_at").alias("av")).sort("company_id", "av")
    j = act.join_asof(
        last, left_on="date", right_on="av", by="company_id", strategy="backward",
        check_sortedness=False,
    )  # fmt: skip
    ok = j.filter(
        pl.col("av").is_not_null()
        & ((pl.col("date") - pl.col("av")).dt.total_days() <= int(th["max_shares_staleness_days"]))
    ).height
    return ok / j.height if j.height else 0.0


def _valuation_blockers(
    tables: dict[str, pl.DataFrame],
    manifest: dict[str, Any],
    m: dict[str, Any],
    th: dict[str, Any],
    as_of: dt.date,
    v: Verdict,
) -> tuple[list[str], list[str]]:
    """Bloqueos y etiquetas de P-VAL (ADR 0065). Se evalúa solo si P-FUND está alcanzado."""
    blockers: list[str] = []
    prov = manifest.get("provenance") or {}
    if prov.get("has_verified_close_raw") is not True:
        blockers.append("el manifiesto no declara `has_verified_close_raw = true`")
    n_ok = int(m.get("n_verified_close_raw", 0))
    n_cmp = int(m.get("n_verification_close_compared", 0))
    if n_ok < int(th["min_verified_real_closes"]):
        blockers.append(
            f"cierres reales verificados {n_ok} < {int(th['min_verified_real_closes'])}"
        )
    if n_cmp < int(th["min_verification_sample"]):
        blockers.append(
            f"muestra de verificación de cierres {n_cmp} < {int(th['min_verification_sample'])}"
        )
    rate = n_ok / n_cmp if n_cmp else 0.0
    v.metrics["verification_hit_rate"] = rate
    if n_cmp and rate < float(th["min_verification_hit_rate"]):
        blockers.append(_lt("tasa de aciertos de cierres", rate, th["min_verification_hit_rate"]))
    cov = _shares_coverage(
        tables["shares_outstanding"], tables["index_membership"], tables["prices_daily"], th, as_of
    )
    v.metrics["shares_member_date_coverage"] = cov
    if cov < float(th["min_member_date_shares_coverage"]):
        blockers.append(_lt("cobertura de acciones", cov, th["min_member_date_shares_coverage"]))
    labels: list[str] = []
    mix = prov.get("close_raw_origin_mix")
    if mix in ("reconstructed", "both"):
        labels.append(
            f"close_raw {'reconstruido' if mix == 'reconstructed' else 'en parte reconstruido'}"
        )
    labels.append(f"acciones semestrales o puntuales, origen {prov.get('shares_origin')}")
    if m.get("shares_available_at_estimated_share", 0.0) > 0:
        labels.append(
            f"fechas de acciones estimadas ({m['shares_available_at_estimated_share']:.0%})"
        )
    if m.get("close_raw_steps_unexplained", 0) > 0:
        labels.append("close_raw con escalones sin split declarado")
    return blockers, labels


def _table_status(report: Report, tables: dict[str, pl.DataFrame]) -> dict[str, str]:
    out = {}
    for name in tables:
        sev = {f.severity for f in report.findings if f.table == name}
        out[name] = NO_APTO if ERROR in sev else ("CON_AVISOS" if WARNING in sev else APTO)
    return out


def _train_checks(
    report: Report,
    tables: dict[str, pl.DataFrame],
    manifest: dict[str, Any],
    th: dict[str, Any],
    profile: str,
    v: Verdict,
    as_of: dt.date,
) -> tuple[list[str], list[str], dict[str, str]]:
    """Devuelve (bloqueos, etiquetas, estado por perfil) para entrenar con ``profile``."""
    m = report.metrics
    px, mem = tables["prices_daily"], tables["index_membership"]
    first, last = _dmin(px["date"]), _dmax(px["date"])
    blocking: list[str] = []
    labels: list[str] = []
    exploratory: list[str] = []
    if manifest.get("is_test_data") is True:
        blocking.append("paquete de prueba: no puede dar un veredicto de entrenamiento real")
    if report.errors:
        blocking.append(f"{len(report.errors)} error(es) en L0-L4: {sorted(report.codes(ERROR))}")
    hz = confirmatory_horizons()
    for n in hz:
        w = disjoint_windows(first, last, n, th)
        v.horizons[f"h{n}"] = {"windows": w, "label": window_label(w, th)}
    labs = [h["label"] for h in v.horizons.values()]
    if labs and all(x == "no_evaluable" for x in labs):
        blocking.append(
            "ningún horizonte confirmatorio es evaluable con rigor (< 4 ventanas disjuntas)"
        )
    elif any(x == "no_evaluable" for x in labs):
        labels.append("algún horizonte confirmatorio no es evaluable con rigor")
    if "exploratorio" in labs:
        exploratory.append(
            "algún horizonte confirmatorio tiene 4 a 9 ventanas (exploratorio, ADR 0007)"
        )
    # cobertura de universo
    if m.get("share_dates_with_membership", 0.0) < float(th["min_dates_with_membership"]):
        blocking.append(
            _lt(
                "fechas con membresía",
                m.get("share_dates_with_membership", 0),
                th["min_dates_with_membership"],
            )
        )
    if m.get("share_member_dates_with_prices", 0.0) < float(th["min_members_with_prices"]):
        blocking.append(
            _lt(
                "miembros-fecha con precio",
                m.get("share_member_dates_with_prices", 0),
                th["min_members_with_prices"],
            )
        )
    if m.get("median_eligible_per_date", 0.0) < float(th["min_eligible_names_per_date"]):
        blocking.append(
            _lt(
                "mediana de elegibles por fecha",
                m.get("median_eligible_per_date", 0),
                th["min_eligible_names_per_date"],
                0,
            )
        )
    elif m.get("median_eligible_per_date", 0.0) < float(th["recommended_median_names_per_date"]):
        labels.append(
            f"universo estrecho: mediana de {m['median_eligible_per_date']:.0f} elegibles por fecha"
        )
    # etiquetas de sesgo de supervivencia
    prov = manifest.get("provenance", {})
    n_exited = int(m.get("n_exited", 0))
    exited_share = (m.get("n_exited_with_prices", 0) / n_exited) if n_exited else 0.0
    survivorship = (
        n_exited == 0
        or bool(prov.get("membership_reconstructed"))
        or exited_share < float(th["min_exited_members_with_prices_share"])
        or m.get("n_members_with_prices", 0) < m.get("n_members", 0)
    )
    if survivorship:
        labels.append("con sesgo de supervivencia")
    q = _price_quality(px, th)
    v.metrics.update(q)
    if q["volume_non_null_share"] < float(th["min_volume_non_null_share"]):
        labels.append("sin filtro de liquidez fiable (volumen incompleto)")
    if q["share_members_null_adj_close_high"] > 0:
        labels.append("empresas con muchos nulos en adj_close")
    if report.codes() & PRICE_WARN_LABELS:
        labels.append("precios con avisos de saltos, huecos o escalones sin evento")
    status: dict[str, str] = {"P-TECH": NO_APTO if blocking else "OK"}
    # perfiles superiores
    fund = tables.get("fundamentals_reported")
    status["P-FUND"] = NO_APTO
    status["P-VAL"] = NO_APTO
    if not blocking and fund is not None:
        fm = _fundamentals_fitness(fund, mem, px, th, as_of)
        v.metrics.update(fm)
        fb = []
        if fm["years_fundamentals_real"] < float(th["min_years_fundamentals_real_available_at"]):
            fb.append(
                _lt(
                    "años de fundamentales con fecha real",
                    fm["years_fundamentals_real"],
                    th["min_years_fundamentals_real_available_at"],
                    1,
                )
            )
        if fm["share_real_available_at"] < float(th["min_real_available_at_share"]):
            fb.append(
                _lt(
                    "informes con fecha real",
                    fm["share_real_available_at"],
                    th["min_real_available_at_share"],
                )
            )
        if fm["fundamentals_member_date_coverage"] < float(
            th["min_member_date_fundamentals_coverage"]
        ):
            fb.append(
                _lt(
                    "cobertura de fundamentales",
                    fm["fundamentals_member_date_coverage"],
                    th["min_member_date_fundamentals_coverage"],
                )
            )
        status["P-FUND"] = NO_APTO if fb else "OK"
        v.metrics["p_fund_blockers"] = fb
        if not fb:
            if m.get("share_available_at_estimated", 0) > 0:
                labels.append(
                    f"fechas estimadas ({m['share_available_at_estimated']:.0%} de las cifras)"
                )
            if not m.get("has_pit_versions", False):
                labels.append("sin versiones point-in-time")
            if "shares_outstanding" in tables:
                vb, vlabels = _valuation_blockers(tables, manifest, m, th, as_of, v)
                status["P-VAL"] = NO_APTO if vb else "OK"
                v.metrics["p_val_blockers"] = vb
                if not vb:
                    labels += vlabels
    return blocking, labels + exploratory_marker(exploratory), status


def exploratory_marker(items: list[str]) -> list[str]:
    return [f"[EXPLORATORIO] {i}" for i in items]


def _infer_checks(
    report: Report,
    tables: dict[str, pl.DataFrame],
    manifest: dict[str, Any],
    th: dict[str, Any],
    v: Verdict,
    as_of: dt.date,
    reference: dt.date,
) -> tuple[list[str], list[str]]:
    blocking: list[str] = []
    labels: list[str] = []
    px, mem = tables["prices_daily"], tables["index_membership"]
    bad_tables = {f.table for f in report.of(ERROR)} & {
        "prices_daily",
        "index_membership",
        "companies",
        "(paquete)",
    }
    if bad_tables:
        blocking.append(f"errores en {sorted(bad_tables)}")
    last = _dmax(px["date"])
    age = (reference - last).days
    v.metrics.update(last_price_date=last, data_age_days=age)
    if last > as_of:
        blocking.append("hay precios posteriores a as_of")
    if age > int(th["infer_max_age_days"]):
        blocking.append(
            f"datos de hace {age} días (> {th['infer_max_age_days']}): data_as_of caducado"
        )
    cur = mem.filter(pl.col("valid_from") <= as_of).filter(
        pl.col("valid_to").is_null() | (pl.col("valid_to") >= as_of)
    )
    ids = cur["company_id"].unique().to_list()
    hist = (
        px.filter(pl.col("company_id").is_in(ids))
        .group_by("company_id")
        .agg(pl.len().alias("n"), pl.col("date").max().alias("last"))
    )
    need = int(th["infer_min_history_sessions"])
    ok = hist.filter((pl.col("n") >= need) & (pl.col("last") >= last - dt.timedelta(days=5))).height
    share = ok / len(ids) if ids else 0.0
    v.metrics.update(n_current_members=len(ids), share_current_members_ready=share)
    if len(ids) < int(th["min_eligible_names_per_date"]):
        blocking.append(f"{len(ids)} miembros vigentes < {th['min_eligible_names_per_date']}")
    if share < float(th["min_members_with_prices"]):
        blocking.append(
            _lt("miembros vigentes con historia y precio", share, th["min_members_with_prices"])
        )
    if manifest.get("is_test_data") is True:
        labels.append("paquete de prueba")
    if report.codes() & PRICE_WARN_LABELS:
        labels.append("precios con avisos de saltos, huecos o escalones sin evento")
    return blocking, labels


def build_verdict(
    report: Report,
    tables: dict[str, pl.DataFrame],
    manifest: dict[str, Any] | None,
    use: str,
    profile: str,
    th: dict[str, Any],
    reference_date: dt.date | None = None,
) -> Verdict:
    v = Verdict(
        use=use,
        profile_requested=profile,
        profile_achieved=None,
        status=NO_APTO,
        thresholds_hash=thresholds_hash(th),
        package_hash=str((manifest or {}).get("package_hash", "")),
        reference_date=str(reference_date) if reference_date else None,
    )
    v.tables = _table_status(report, tables)
    v.metrics.update({k: val for k, val in report.metrics.items() if k != "max_gap_by_company"})
    if (
        manifest is None
        or not {"prices_daily", "index_membership"} <= set(tables)
        or "max_gap_by_company" not in report.metrics
    ):
        v.blocking = [f"no se pudo evaluar: {sorted(report.codes(ERROR))}"]
        return v
    as_of = dt.date.fromisoformat(str(manifest["as_of"]))
    if use == "infer":
        blocking, labels = _infer_checks(
            report, tables, manifest, th, v, as_of, reference_date or dt.date.today()
        )
        v.blocking, v.labels = blocking, labels
        v.profile_achieved = None if blocking else "P-TECH"
        v.status = NO_APTO if blocking else (CON_ETIQUETA if labels else APTO)
        return v
    blocking, labels, status = _train_checks(report, tables, manifest, th, profile, v, as_of)
    v.blocking = blocking
    v.profiles = status
    expl = [x for x in labels if x.startswith("[EXPLORATORIO]")]
    v.labels = [x for x in labels if not x.startswith("[EXPLORATORIO]")]
    order = ("P-TECH", "P-FUND", "P-VAL")
    reached = [p for p in order if status.get(p) == "OK"]
    # perfil alcanzado = el mayor de la cadena acumulativa
    chain = None
    for p in order:
        if status.get(p) == "OK":
            chain = p
        else:
            break
    v.profile_achieved = chain
    wanted = order.index(profile)
    if blocking or chain is None:
        v.status = NO_APTO
    elif order.index(chain) < wanted:
        v.status = NO_APTO
        v.blocking.append(
            f"el perfil pedido {profile} no se alcanza; el mayor alcanzado es {chain}"
        )
    elif expl:
        v.status = EXPLORATORIO
        v.labels += [x.removeprefix("[EXPLORATORIO] ") for x in expl]
    else:
        v.status = CON_ETIQUETA if v.labels else APTO
    _ = reached
    return v


def render_verdict(v: Verdict) -> str:
    lines = [
        "# Veredicto",
        "",
        f"- Uso: **{v.use}** · perfil pedido **{v.profile_requested}** · "
        f"alcanzado **{v.profile_achieved}**",
        f"- Resultado: **{v.status}**",
        f"- Paquete `{v.package_hash[:16]}` · validador {v.validator_version} · "
        f"contrato {v.contract_version} · umbrales `{v.thresholds_hash}`",
        "",
    ]
    if v.blocking:
        lines += ["## Motivos de rechazo", ""] + [f"- {b}" for b in v.blocking] + [""]
    if v.labels:
        lines += (
            [
                "## Etiquetas obligatorias",
                "",
                "Deben aparecer en cada métrica e informe que use este paquete:",
                "",
            ]
            + [f"- {x}" for x in v.labels]
            + [""]
        )
    if v.horizons:
        lines += [
            "## Horizontes confirmatorios (estimación por fórmula, no oficial)",
            "",
            "| Horizonte | Ventanas disjuntas | Etiqueta |",
            "|---|---|---|",
        ]
        lines += [f"| {k} | {h['windows']} | {h['label']} |" for k, h in sorted(v.horizons.items())]
        lines.append("")
    if v.profiles:
        lines += ["## Perfiles", ""] + [f"- {k}: {s}" for k, s in v.profiles.items()] + [""]
    lines += ["## Por tabla", ""] + [f"- `{k}`: {s}" for k, s in sorted(v.tables.items())] + [""]
    lines += (
        ["## Lo que este validador NO puede comprobar", ""]
        + [f"- {x}" for x in v.not_checkable]
        + [""]
    )
    return "\n".join(lines)


def to_finding(v: Verdict) -> Finding:
    return Finding(
        "L5",
        f"VERDICT_{v.status}",
        ERROR if v.status == NO_APTO else WARNING,
        "(paquete)",
        f"veredicto {v.status}",
    )
