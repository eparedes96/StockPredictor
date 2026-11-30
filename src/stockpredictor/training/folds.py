"""Folds walk-forward con purga, embargo y reserva global (CV-6, ADR 0042; ADR 0008, 0021, 0038).

Todo se razona sobre la tabla de **fechas de decisión** (una fila por fecha, no por empresa) con
``date, si, exit_si, entry_date, label_end_date`` (``si`` = índice de sesión). Un fold es un par de
tablas de fechas (train y test); las filas del panel se seleccionan por fecha con
:meth:`Fold.rows`. Invariantes de cada fold (los comprueba :func:`check_fold`):

* ``exit_si`` de todo el train ``+ embargo_sessions < primera sesión del bloque de test``: las
  etiquetas del train terminan antes del test (purga por ``label_end_date``, ADR 0008);
* train y test no comparten fechas;
* ninguna fecha reservada (ADR 0021) en train, validación interna ni test de desarrollo, y la
  etiqueta de todo lo de desarrollo termina antes de la reserva menos el embargo.

Ventana expansiva (el train empieza en el primer dato). El primer fold usa los mismos límites que
P1-0 (``evaluation.windows.oos_bounds``): el train mínimo son los ``min_train_years``
años desde el primer precio y el test empieza tras la purga y el embargo. Los bloques de test miden
``min_test_years`` años y avanzan ``step_months``; el último absorbe el resto de fechas de
desarrollo (nunca queda un bloque más corto que el mínimo). Solo polars y numpy; nada se ajusta
con datos de test (el contrato de ``fit`` por fold está en :func:`fit_fold`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
import polars as pl

from stockpredictor.evaluation import windows

DECISION_COLUMNS = ("date", "si", "exit_si", "entry_date", "label_end_date")


class FoldLeakageError(RuntimeError):
    """Un fold viola la purga, el embargo o la reserva global."""


class InsufficientDataError(ValueError):
    """No caben ni el train mínimo ni un bloque de test completo."""


def add_months(d: dt.date, months: int) -> dt.date:
    """``d`` desplazado ``months`` meses; el día se recorta al último del mes si hace falta."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    for day in (d.day, 30, 29, 28):
        try:
            return dt.date(year, month, day)
        except ValueError:
            continue
    raise AssertionError("fecha inalcanzable")  # pragma: no cover


@dataclass(frozen=True)
class FoldParams:
    """Cantidades de validación. Las cinco primeras son las firmadas en ``preregistered.yaml``."""

    min_train_years: int
    min_test_years: int
    step_months: int
    embargo_sessions: int
    final_test_years: int
    inner_n_splits: int = 3  # estructural (validation.yaml); ver ADR 0042

    def __post_init__(self) -> None:
        if self.step_months < 12 * self.min_test_years:
            raise ValueError("step_months < bloque de test: los bloques de test se solaparían")
        if min(self.min_train_years, self.min_test_years, self.final_test_years) < 1:
            raise ValueError("años de train, test y reserva deben ser >= 1")
        if self.embargo_sessions < 0 or self.inner_n_splits < 1:
            raise ValueError("embargo >= 0 e inner_n_splits >= 1")

    @classmethod
    def from_config(
        cls, preregistered: dict[str, Any], validation: dict[str, Any] | None = None
    ) -> FoldParams:
        """Lee las cantidades firmadas (``load_signed``) y, si se pasa, ``validation.yaml``."""
        inner = ((validation or {}).get("inner") or {}).get("n_splits", 3)
        return cls(
            min_train_years=int(preregistered["min_train_years"]),
            min_test_years=int(preregistered["min_test_years"]),
            step_months=int(preregistered["step_months"]),
            embargo_sessions=int(preregistered["embargo_sessions"]),
            final_test_years=int(preregistered["final_test_years"]),
            inner_n_splits=int(inner),
        )


def decision_table(skeleton: pl.DataFrame) -> pl.DataFrame:
    """Una fila por fecha de decisión a partir del esqueleto del panel (``build_skeleton``).

    Conserva las fechas sin madurar (``label_available = False``) con ``exit_si`` nulo: nunca caen
    en train ni en test, pero la reserva las cuenta. Solo fechas con algún miembro del universo.
    """
    s = skeleton
    if "in_universe" in s.columns:
        s = s.filter(pl.col("in_universe"))
    return (
        s.group_by("date")
        .agg(
            pl.col("si").first(),
            pl.col("exit_si").first(),
            pl.col("entry_date").first(),
            pl.col("label_end_date").first(),
            pl.col("label_available").first(),
        )
        .sort("date")
        .select(*DECISION_COLUMNS, "label_available")
    )


@dataclass(frozen=True)
class Fold:
    index: int
    train: pl.DataFrame  # fechas de decisión del train (DECISION_COLUMNS)
    test: pl.DataFrame
    test_lo: dt.date  # inicio nominal del bloque de test (incluido)
    test_hi: dt.date  # fin nominal (excluido)
    test_start_si: int  # primera sesión del bloque; la purga se mide contra ella

    def rows(self, data: pl.DataFrame, which: str) -> pl.DataFrame:
        """Filas de ``data`` (columna ``date``) cuya fecha está en el train o en el test."""
        dates = {"train": self.train, "test": self.test}[which]["date"]
        return data.filter(pl.col("date").is_in(dates.implode()))


@dataclass(frozen=True)
class FoldPlan:
    params: FoldParams
    folds: tuple[Fold, ...]
    reserved: pl.DataFrame  # fechas de decisión del bloque reservado (todas, maduras o no)
    reserve_start: dt.date
    reserve_si: int  # primera sesión de la reserva
    exit_limit_si: int  # ``exit_si`` de todo lo de desarrollo es menor que esto
    dev_end: dt.date  # última fecha de decisión de desarrollo
    extra: dict[str, Any] = field(default_factory=dict)


def _session_si_at_or_after(sessions: pl.DataFrame, d: dt.date) -> int:
    s = sessions.filter(pl.col("date") >= d)["si"]
    if s.is_empty():
        raise InsufficientDataError(f"no hay sesión desde {d}")
    return int(s.min())  # type: ignore[arg-type]


def walk_forward_splits(
    decisions: pl.DataFrame, sessions: pl.DataFrame, params: FoldParams
) -> FoldPlan:
    """Plan de folds expansivos con purga, embargo y reserva global.

    ``decisions`` sale de :func:`decision_table`; ``sessions`` es ``sessions_table`` (``si, date``).
    """
    all_dec = decisions.sort("date")
    mature = all_dec.filter(pl.col("exit_si").is_not_null())
    if mature.is_empty():
        raise InsufficientDataError("sin fechas con etiqueta madura")
    data_start = sessions["date"].min()
    bounds = windows.oos_bounds(
        sessions,
        mature.select("date", "si", "exit_si"),
        prices_from=data_start,  # type: ignore[arg-type]
        train_years=params.min_train_years,
        embargo_sessions=params.embargo_sessions,
        final_test_years=params.final_test_years,
    )
    assert bounds.reserve_start is not None
    reserve_si = _session_si_at_or_after(sessions, bounds.reserve_start)
    reserved = all_dec.filter(pl.col("date") >= bounds.reserve_start)
    dev = mature.filter(
        (pl.col("date") < bounds.reserve_start) & (pl.col("exit_si") < bounds.exit_limit_si)
    )
    if dev.is_empty():
        raise InsufficientDataError("sin fechas de desarrollo")
    dev_end: dt.date = dev["date"].max()  # type: ignore[assignment]
    gaps = dev["date"].diff().drop_nulls().dt.total_days()
    tol = dt.timedelta(days=int(gaps.max()) if gaps.len() else 0)  # type: ignore[arg-type]

    sess_date = dict(zip(sessions["si"].to_list(), sessions["date"].to_list(), strict=True))
    if bounds.test_start_si not in sess_date:
        raise InsufficientDataError("el train mínimo agota la serie: no queda test")
    lo0 = sess_date[bounds.test_start_si]
    test_months = 12 * params.min_test_years
    starts: list[tuple[dt.date, dt.date]] = []
    k = 0
    while True:
        lo = add_months(lo0, k * params.step_months)
        hi = add_months(lo, test_months)
        if dev_end < hi - tol:
            break
        starts.append((lo, hi))
        k += 1
    if not starts:
        raise InsufficientDataError(
            f"no cabe un bloque de test de {params.min_test_years} año(s) tras el train mínimo "
            f"({lo0} a {dev_end})"
        )
    # El último bloque absorbe las fechas de desarrollo restantes.
    starts[-1] = (starts[-1][0], dev_end + dt.timedelta(days=1))

    folds: list[Fold] = []
    for lo, hi in starts:
        test = dev.filter((pl.col("date") >= lo) & (pl.col("date") < hi))
        if test.is_empty():
            continue
        lo_si = _session_si_at_or_after(sessions, lo)
        train = dev.filter(pl.col("exit_si") <= lo_si - params.embargo_sessions - 1)
        if train.is_empty():
            continue
        fold = Fold(
            index=len(folds),
            train=train.select(DECISION_COLUMNS),
            test=test.select(DECISION_COLUMNS),
            test_lo=lo,
            test_hi=hi,
            test_start_si=lo_si,
        )
        folds.append(fold)
    plan = FoldPlan(
        params=params,
        folds=tuple(folds),
        reserved=reserved.select(DECISION_COLUMNS),
        reserve_start=bounds.reserve_start,
        reserve_si=reserve_si,
        exit_limit_si=bounds.exit_limit_si,
        dev_end=dev_end,
    )
    for f in plan.folds:
        check_fold(f, plan)
    return plan


def _check_dev_dates(df: pl.DataFrame, plan: FoldPlan, where: str) -> None:
    if df.is_empty():
        return
    if (df["date"] >= plan.reserve_start).any():
        raise FoldLeakageError(f"{where}: contiene fechas del bloque reservado (ADR 0021)")
    if df["exit_si"].is_null().any():
        raise FoldLeakageError(f"{where}: contiene fechas con etiqueta sin madurar")
    if int(df["exit_si"].max()) >= plan.exit_limit_si:  # type: ignore[arg-type]
        raise FoldLeakageError(f"{where}: una etiqueta llega a la reserva (purga y embargo)")


def check_fold(fold: Fold, plan: FoldPlan) -> None:
    """Falla con :class:`FoldLeakageError` si el fold viola purga, embargo o reserva global."""
    _check_dev_dates(fold.train, plan, f"fold {fold.index} train")
    _check_dev_dates(fold.test, plan, f"fold {fold.index} test")
    if fold.train.is_empty() or fold.test.is_empty():
        raise FoldLeakageError(f"fold {fold.index}: train o test vacío")
    if not fold.train["date"].is_in(fold.test["date"].implode()).not_().all():
        raise FoldLeakageError(f"fold {fold.index}: hay fechas en train y en test")
    emb = plan.params.embargo_sessions
    if int(fold.train["exit_si"].max()) + emb >= fold.test_start_si:  # type: ignore[arg-type]
        raise FoldLeakageError(f"fold {fold.index}: el train llega al test (purga/embargo)")
    if int(fold.test["si"].min()) < fold.test_start_si:  # type: ignore[arg-type]
        raise FoldLeakageError(f"fold {fold.index}: test antes de su inicio")
    if fold.train["label_end_date"].max() >= fold.test["date"].min():  # type: ignore[operator]
        raise FoldLeakageError(f"fold {fold.index}: label_end_date del train >= inicio del test")


@dataclass(frozen=True)
class InnerSplit:
    train: pl.DataFrame
    val: pl.DataFrame


def inner_splits(
    train: pl.DataFrame, n_splits: int, embargo_sessions: int, plan: FoldPlan | None = None
) -> list[InnerSplit]:
    """Validación interna expansiva dentro del train de un fold (ajuste de alfa).

    Las fechas del train se parten en ``n_splits + 1`` tramos contiguos del mismo tamaño; el split
    ``i`` valida en el tramo ``i`` y entrena con las fechas anteriores cuya etiqueta termina antes
    del tramo menos el embargo. Nunca toca el test ni la reserva (con ``plan`` se verifica).
    """
    t = train.sort("date")
    if plan is not None:
        _check_dev_dates(t, plan, "inner train")
    n = t.height
    if n < n_splits + 1:
        raise InsufficientDataError("train con menos fechas que tramos internos")
    edges = np.linspace(0, n, n_splits + 2).astype(int)
    out: list[InnerSplit] = []
    for i in range(1, n_splits + 1):
        val = t[int(edges[i]) : int(edges[i + 1])]
        start_si = int(val["si"].min())  # type: ignore[arg-type]
        tr = t.filter(pl.col("exit_si") <= start_si - embargo_sessions - 1)
        if tr.is_empty() or val.is_empty():
            continue
        if int(tr["exit_si"].max()) + embargo_sessions >= start_si:  # type: ignore[arg-type]
            raise FoldLeakageError("inner split: el train llega a la validación")
        out.append(InnerSplit(train=tr, val=val))
    if not out:
        raise InsufficientDataError("ningún split interno con train tras la purga")
    return out


class StatefulTransformer(Protocol):
    """Transformador con estado (``RobustZ``, imputador, escalador): ``fit`` solo con train."""

    def fit(self, train: pl.DataFrame, columns: Sequence[str]) -> Any: ...

    def transform(self, df: pl.DataFrame) -> pl.DataFrame: ...


@dataclass(frozen=True)
class FoldData:
    transformer: Any
    train: pl.DataFrame
    test: pl.DataFrame


def fit_fold(
    fold: Fold,
    data: pl.DataFrame,
    make_transformer: Callable[[], StatefulTransformer],
    columns: Sequence[str],
) -> FoldData:
    """Contrato de ``fit`` por fold: crea el transformador, lo ajusta SOLO con las filas del train
    del fold y transforma train y test con ese estado. ``data`` trae ``date``."""
    train = fold.rows(data, "train")
    test = fold.rows(data, "test")
    tr = make_transformer()
    tr.fit(train, columns)
    return FoldData(transformer=tr, train=tr.transform(train), test=tr.transform(test))


def fold_n_eff(fold: Fold, horizon_days: int) -> dict[str, float | int]:
    """N_eff de las fechas de test del fold (tamaño de la submuestra disjunta; ADR 0022)."""
    return windows.n_eff(fold.test.select("entry_date", "label_end_date"), horizon_days)


def fold_subsamples(fold: Fold, horizon_days: int) -> list[np.ndarray]:
    """Submuestras de etiquetas disjuntas del test del fold, una por desfase inicial.

    Los índices se refieren a ``fold.test`` ordenado por fecha de entrada (``entry_date``).
    """
    d = fold.test.sort("entry_date")
    return windows.subsample_indices(
        windows.date_days(d["entry_date"]), windows.date_days(d["label_end_date"]), horizon_days
    )


def plan_table(plan: FoldPlan, horizon_days: int) -> pl.DataFrame:
    """Una fila por fold con fechas, tamaños y N_eff (lo escribe CV-8 en el manifiesto)."""
    rows = []
    for f in plan.folds:
        ne = fold_n_eff(f, horizon_days)
        rows.append(
            {
                "fold": f.index,
                "train_first": f.train["date"].min(),
                "train_last": f.train["date"].max(),
                "train_label_end_max": f.train["label_end_date"].max(),
                "test_lo": f.test_lo,
                "test_first": f.test["date"].min(),
                "test_last": f.test["date"].max(),
                "n_train_dates": f.train.height,
                "n_test_dates": f.test.height,
                "n_eff": ne["n_eff"],
                "n_eff_min": ne["n_eff_min"],
                "n_eff_max": ne["n_eff_max"],
            }
        )
    return pl.DataFrame(rows)


def render_diagram(plan: FoldPlan, sessions: pl.DataFrame) -> str:
    """Diagrama de texto: un carácter por trimestre. ``T`` train, ``E`` test, ``R`` reserva,
    ``-`` purga/embargo o sin fechas de decisión del rol."""
    first: dt.date = sessions["date"].min()  # type: ignore[assignment]
    last: dt.date = sessions["date"].max()  # type: ignore[assignment]
    quarters = [
        (y, q) for y in range(first.year, last.year + 1) for q in range(4)
    ]  # trimestre q: meses 3q+1..3q+3

    def key(d: dt.date) -> tuple[int, int]:
        return d.year, (d.month - 1) // 3

    def keys(df: pl.DataFrame) -> set[tuple[int, int]]:
        return {key(d) for d in df["date"].to_list()}

    res = keys(plan.reserved)
    lines = ["año  " + "".join(f"{y % 100:<4d}" for y in range(first.year, last.year + 1))]
    for f in plan.folds:
        tr, te = keys(f.train), keys(f.test)
        row = "".join(
            "E" if k in te else "T" if k in tr else "R" if k in res else "-" for k in quarters
        )
        lines.append(f"f{f.index:<3d} {row}")
    lines.append("res  " + "".join("R" if k in res else "." for k in quarters))
    return "\n".join(lines)
