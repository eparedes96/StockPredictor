"""Descarga de las cuentas semestrales del IPP de la CNMV a ``raw`` (FS-1, ADR 0054).

Flujo (WebForms, ``cnmv.es/ipps/default.aspx``): GET -> POST modo 3 (entidades emisoras) -> por
emisor un POST (``drpEntidades``) que devuelve sus periodos con ``nreg`` -> por periodo un GET de
``detalleifialdia.aspx?nreg=`` (fecha de publicación, ``available_at``) y un GET del XBRL de
instancia. Reglas de ``raw`` como en Yahoo/Bolsamanía (ADR 0033): límite de tasa, backoff ante
429/5xx, parada ante respuestas anómalas (sin evasión de controles), caché por instantánea, archivos
inmutables con manifiesto y sha256. Todo es reanudable: lo ya descargado no se vuelve a pedir.

Claves del manifiesto (``ticker``): ``issuer:<código>``, ``detail:<nreg>``, ``xbrl:<nreg>``.
"""

from __future__ import annotations

import csv
import datetime as dt
import gzip
import logging
import random
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import requests

from stockpredictor.extraction.cnmv_ipp_parse import (
    Detail,
    IppParseError,
    Issuer,
    PeriodRef,
    hidden_fields,
    parse_detail,
    parse_issuers,
    parse_periods,
    scan_xbrl,
)
from stockpredictor.extraction.manifest import (
    MANIFEST_NAME,
    ManifestRow,
    append_row,
    latest_by_ticker,
    sha256_bytes,
    write_immutable,
)
from stockpredictor.extraction.yahoo import HttpResult, RunAborted

log = logging.getLogger("stockpredictor.extraction.cnmv_ipp")

PROVIDER = "cnmv_ipp"
BASE = "https://www.cnmv.es"
IPP_URL = BASE + "/ipps/default.aspx"
DETAIL_URL = BASE + "/portal/aldia/detalleifialdia.aspx?nreg={nreg}"
XBRL_URL = BASE + "/portal/consultas/wuc/descargaxbrlipp.ashx?t={guid}"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0 Safari/537.36"
)
# ``ok`` y los estados definitivos no se vuelven a pedir. ``no_detail`` (HTTP 400 en la página de
# detalle) es lo observado para los periodos anteriores al 2008-S1; se cuenta en el informe.
DONE_STATUSES = {"ok", "no_detail", "no_xbrl", "empty_xbrl"}
DOCUMENTS_NAME = "documents.csv"
ISSUERS_NAME = "issuers.csv"

Transport = Callable[[str, str, dict[str, str] | None], HttpResult]


@dataclass(frozen=True)
class IppSettings:
    min_interval: float = 1.5
    jitter: float = 0.3
    max_retries: int = 4
    backoff_base: float = 30.0
    backoff_max: float = 300.0
    max_consecutive_errors: int = 3


def requests_transport(timeout: float = 60.0) -> Transport:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    def call(method: str, url: str, form: dict[str, str] | None) -> HttpResult:
        if method == "POST":
            resp = session.post(url, data=form, timeout=timeout)
        else:
            resp = session.get(url, timeout=timeout)
        return HttpResult(resp.status_code, resp.content, dict(resp.headers))

    return call


@dataclass
class Fetched:
    status: str  # ok | client_error | error | rate_limited
    http_status: int | None
    body: bytes
    attempts: int
    error: str = ""


class IppClient:
    def __init__(
        self,
        transport: Transport | None = None,
        settings: IppSettings | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        rng: random.Random | None = None,
    ) -> None:
        self.transport = transport or requests_transport()
        self.settings = settings or IppSettings()
        self._sleep = sleep
        self._monotonic = monotonic
        self._rng = rng or random.Random(0)
        self._last: float | None = None

    def _throttle(self) -> None:
        if self._last is not None:
            wait = self.settings.min_interval + self._rng.uniform(0, self.settings.jitter)
            remaining = wait - (self._monotonic() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._monotonic()

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        delay = min(self.settings.backoff_base * 2**attempt, self.settings.backoff_max)
        if retry_after and retry_after.isdigit():
            delay = max(delay, min(float(retry_after), self.settings.backoff_max))
        return delay

    def request(self, method: str, url: str, form: dict[str, str] | None = None) -> Fetched:
        """429/5xx/red: backoff y reintento. Otros 4xx: ``client_error`` sin reintento."""
        attempts = 0
        last_status: int | None = None
        last_body = b""
        last_error = ""
        while attempts <= self.settings.max_retries:
            self._throttle()
            attempts += 1
            retry_after: str | None = None
            try:
                res = self.transport(method, url, form)
            except requests.RequestException as exc:
                last_status, last_body, last_error = None, b"", f"red: {type(exc).__name__}"
            else:
                last_status, last_body = res.status, res.body
                if res.status == 200:
                    return Fetched("ok", 200, res.body, attempts)
                retry_after = res.headers.get("Retry-After")
                last_error = f"HTTP {res.status}"
                if res.status != 429 and res.status < 500:
                    return Fetched("client_error", res.status, res.body, attempts, last_error)
            if attempts > self.settings.max_retries:
                break
            delay = self._backoff(attempts - 1, retry_after)
            log.warning("%s; reintento %d en %.0f s", last_error, attempts, delay)
            self._sleep(delay)
        status = "rate_limited" if last_status == 429 else "error"
        return Fetched(status, last_status, last_body, attempts, last_error)


# --------------------------------------------------------------------------------------------
# Instantánea
# --------------------------------------------------------------------------------------------


def snapshot_dir(raw_dir: Path, snapshot_id: str) -> Path:
    return raw_dir / "fundamentals" / "cnmv" / snapshot_id


@dataclass
class RunSummary:
    issuers_total: int = 0
    issuers_done: int = 0
    periods_listed: int = 0
    requested: int = 0
    cached: int = 0
    ok: int = 0
    no_detail: int = 0
    no_xbrl: int = 0
    failed: int = 0
    aborted: str = ""


DOC_COLUMNS = [
    "nreg",
    "issuer_code",
    "issuer_cif",
    "period_label",
    "period_start",
    "period_end",
    "semester",
    "fiscal_year",
    "published_at",
    "xbrl_guid",
    "has_pdf",
    "detail_status",
    "xbrl_status",
]


def _append_csv(path: Path, columns: list[str], row: Mapping[str, object]) -> None:
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        if new:
            w.writeheader()
        w.writerow({k: ("" if v is None else v) for k, v in row.items()})
        fh.flush()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf8") as fh:
        return list(csv.DictReader(fh))


def _store(sdir: Path, rel: str, body: bytes) -> bytes:
    stored = gzip.compress(body, mtime=0)
    write_immutable(sdir / rel, stored)
    return stored


def _row(
    snapshot_id: str,
    key: str,
    issuer: str,
    url: str,
    f: Fetched,
    status: str,
    rel: str,
    stored: bytes,
    *,
    n_rows: int | None = None,
    first: str = "",
    last: str = "",
    name: str = "",
    error: str = "",
) -> ManifestRow:
    return ManifestRow(
        snapshot_id=snapshot_id,
        ticker=key,
        company_id=issuer,
        provider=PROVIDER,
        url=url,
        downloaded_at=dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        http_status=f.http_status,
        status=status,
        file=rel,
        sha256=sha256_bytes(stored) if rel else "",
        bytes=len(stored) if rel else None,
        n_rows=n_rows,
        first_date=first,
        last_date=last,
        currency="",
        exchange="",
        long_name=name,
        attempts=f.attempts,
        error=error,
    )


class _Abort(RuntimeError):
    pass


def _safe(code: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", code).strip("_")


def _save_anomaly(sdir: Path, issuer: Issuer, body: bytes) -> None:
    """Guarda la respuesta anómala para diagnóstico (no sustituye a ``raw``)."""
    name = f"anomalies/{_safe(issuer.code)}.{sha256_bytes(body)[:8]}.html.gz"
    if not (sdir / name).exists():
        write_immutable(sdir / name, gzip.compress(body, mtime=0))


def _fresh_base_form(client: IppClient) -> dict[str, str] | None:
    first = client.request("GET", IPP_URL)
    if first.status != "ok":
        return None
    form = hidden_fields(first.body.decode("utf8", errors="replace"))
    form.update({"__EVENTTARGET": "wArbol$drpModoBusqueda", "wArbol$drpModoBusqueda": "3"})
    modo = client.request("POST", IPP_URL, form)
    if modo.status != "ok":
        return None
    return hidden_fields(modo.body.decode("utf8", errors="replace"))


def download_snapshot(
    raw_dir: Path,
    snapshot_id: str,
    client: IppClient,
    *,
    only: Sequence[str] | None = None,
    max_issuers: int | None = None,
    min_year: int | None = None,
) -> RunSummary:
    """Descarga emisores -> periodos -> detalle -> XBRL (reanudable). Para ante bloqueo.

    ``only``: subcadenas (sin mayúsculas) del código, CIF o nombre del emisor.
    ``min_year``: ignora periodos de ejercicios anteriores (no se usa en la descarga completa).
    """
    sdir = snapshot_dir(raw_dir, snapshot_id)
    manifest = sdir / MANIFEST_NAME
    docs_path = sdir / DOCUMENTS_NAME
    done = latest_by_ticker(manifest)
    summary = RunSummary()
    consecutive = {"n": 0}

    def fail(key: str, f: Fetched, why: str) -> None:
        summary.failed += 1
        consecutive["n"] += 1
        log.error("%s: %s (%s)", key, f.status, why)
        if f.status == "rate_limited" or consecutive["n"] >= client.settings.max_consecutive_errors:
            summary.aborted = why or f.status
            raise _Abort(
                f"parada tras {f.status} en {key} ({why}); "
                f"relanzar con --snapshot {snapshot_id} para reanudar"
            )

    def _list_periods(
        issuer: Issuer, form: dict[str, str]
    ) -> tuple[Fetched, list[PeriodRef] | None]:
        f_form = dict(form)
        f_form.update({"__EVENTTARGET": "wArbol$drpEntidades", "wArbol$drpEntidades": issuer.code})
        res = client.request("POST", IPP_URL, f_form)
        if res.status != "ok":
            return res, None
        try:
            return res, parse_periods(res.body.decode("utf8", errors="replace"))
        except IppParseError:
            return res, None

    # 1) Lista de emisores y estado de formulario compartido (el estado base se reutiliza).
    first = client.request("GET", IPP_URL)
    if first.status != "ok":
        raise RunAborted(f"GET inicial del IPP: {first.error}", summary)  # type: ignore[arg-type]
    try:
        form = hidden_fields(first.body.decode("utf8", errors="replace"))
        form.update({"__EVENTTARGET": "wArbol$drpModoBusqueda", "wArbol$drpModoBusqueda": "3"})
        modo = client.request("POST", IPP_URL, form)
        if modo.status != "ok":
            raise RunAborted(f"POST modo entidades: {modo.error}", summary)  # type: ignore[arg-type]
        page = modo.body.decode("utf8", errors="replace")
        issuers = parse_issuers(page)
        base_form = hidden_fields(page)
    except IppParseError as exc:
        raise RunAborted(f"respuesta anómala del IPP: {exc}", summary) from exc  # type: ignore[arg-type]
    if "issuers_html" not in done:
        stored = (
            _store(sdir, "issuers.html.gz", modo.body)
            if not (sdir / "issuers.html.gz").exists()
            else b""
        )
        if stored:
            append_row(
                manifest,
                _row(snapshot_id, "issuers_html", "", IPP_URL, modo, "ok", "issuers.html.gz",
                     stored, n_rows=len(issuers)),
            )  # fmt: skip
    if not (sdir / ISSUERS_NAME).exists():
        for it in issuers:
            _append_csv(
                sdir / ISSUERS_NAME,
                ["code", "cif", "issuer_type", "name"],
                {"code": it.code, "cif": it.cif, "issuer_type": it.issuer_type, "name": it.name},
            )
    selected: list[Issuer] = issuers
    if only:
        needles = [o.lower() for o in only]
        selected = [
            i for i in issuers if any(n in f"{i.code} {i.cif} {i.name}".lower() for n in needles)
        ]
    if max_issuers is not None:
        selected = selected[:max_issuers]
    summary.issuers_total = len(selected)
    doc_state = {r["nreg"]: r for r in read_csv(docs_path)}

    try:
        for i_idx, issuer in enumerate(selected, 1):
            ikey = f"issuer:{issuer.code}"
            prev = done.get(ikey)
            rel_list = f"issuers/{_safe(issuer.code)}.html.gz"
            periods: list[PeriodRef]
            if prev and prev["status"] in DONE_STATUSES:
                summary.cached += 1
                body = gzip.decompress((sdir / prev["file"]).read_bytes())
                periods = parse_periods(body.decode("utf8", errors="replace"))
            else:
                summary.requested += 1
                res, periods_or_none = _list_periods(issuer, base_form)
                if periods_or_none is None:
                    # El estado de formulario pudo caducar: se renueva una vez y se reintenta.
                    _save_anomaly(sdir, issuer, res.body)
                    renewed = _fresh_base_form(client)
                    if renewed is not None:
                        base_form = renewed
                        res, periods_or_none = _list_periods(issuer, base_form)
                if res.status != "ok":
                    fail(ikey, res, res.error)
                    continue
                if periods_or_none is None:
                    _save_anomaly(sdir, issuer, res.body)
                    why = "sin desplegable de periodos (wArbol$drpPeriodosEnt)"
                    fail(ikey, Fetched("error", res.http_status, res.body, res.attempts), why)
                    continue
                periods = periods_or_none
                consecutive["n"] = 0
                stored = _store(sdir, rel_list, res.body)
                append_row(
                    manifest,
                    _row(snapshot_id, ikey, issuer.code, IPP_URL, res, "ok", rel_list, stored,
                         n_rows=len(periods), name=issuer.name),
                )  # fmt: skip
            summary.periods_listed += len(periods)
            for p in periods:
                if min_year and p.fiscal_year and p.fiscal_year < min_year:
                    continue
                _fetch_period(
                    sdir, manifest, docs_path, snapshot_id, client, issuer, p, done, doc_state,
                    summary, consecutive, fail,
                )  # fmt: skip
            summary.issuers_done += 1
            log.info(
                "[emisor %d/%d] %s: %d periodos (ok=%d sin_detalle=%d sin_xbrl=%d fallos=%d)",
                i_idx, len(selected), issuer.name, len(periods), summary.ok, summary.no_detail,
                summary.no_xbrl, summary.failed,
            )  # fmt: skip
    except _Abort as exc:
        log.error("%s", exc)
        raise RunAborted(str(exc), summary) from exc  # type: ignore[arg-type]
    return summary


def _write_doc(
    docs_path: Path,
    doc_state: dict[str, dict[str, str]],
    p: PeriodRef,
    issuer: Issuer,
    detail: Detail | None,
    detail_status: str,
    xbrl_status: str,
) -> None:
    if p.nreg in doc_state and doc_state[p.nreg].get("xbrl_status") == xbrl_status:
        return
    row = {
        "nreg": p.nreg,
        "issuer_code": issuer.code,
        "issuer_cif": issuer.cif,
        "period_label": p.label,
        "period_start": detail.period_start if detail else "",
        "period_end": detail.period_end if detail else "",
        "semester": detail.semester if detail else p.semester,
        "fiscal_year": detail.fiscal_year if detail else p.fiscal_year,
        "published_at": detail.published_at if detail else "",
        "xbrl_guid": detail.xbrl_guid if detail else "",
        "has_pdf": detail.has_pdf if detail else "",
        "detail_status": detail_status,
        "xbrl_status": xbrl_status,
    }
    _append_csv(docs_path, DOC_COLUMNS, row)
    doc_state[p.nreg] = {k: str(v) for k, v in row.items()}


def _fetch_period(
    sdir: Path,
    manifest: Path,
    docs_path: Path,
    snapshot_id: str,
    client: IppClient,
    issuer: Issuer,
    p: PeriodRef,
    done: dict[str, dict[str, str]],
    doc_state: dict[str, dict[str, str]],
    summary: RunSummary,
    consecutive: dict[str, int],
    fail: Callable[[str, Fetched, str], None],
) -> None:
    dkey, xkey = f"detail:{p.nreg}", f"xbrl:{p.nreg}"
    url = DETAIL_URL.format(nreg=p.nreg)
    ddone = done.get(dkey)
    detail: Detail | None = None
    detail_status = ""
    if ddone and ddone["status"] in DONE_STATUSES:
        summary.cached += 1
        detail_status = ddone["status"]
        if detail_status == "ok":
            body = gzip.decompress((sdir / ddone["file"]).read_bytes())
            detail = parse_detail(body.decode("utf8", errors="replace"))
    else:
        summary.requested += 1
        res = client.request("GET", url)
        if res.status == "client_error" and res.http_status == 400:
            # Observado para periodos anteriores al 2008-S1: la página de detalle no existe.
            consecutive["n"] = 0
            detail_status = "no_detail"
            append_row(
                manifest,
                _row(snapshot_id, dkey, issuer.code, url, res, "no_detail", "", b"",
                     name=p.label, error="HTTP 400"),
            )  # fmt: skip
            summary.no_detail += 1
        elif res.status != "ok":
            fail(dkey, res, res.error)
            return
        else:
            try:
                detail = parse_detail(res.body.decode("utf8", errors="replace"))
            except IppParseError as exc:
                fail(dkey, Fetched("error", res.http_status, res.body, res.attempts), str(exc))
                return
            rel = f"detail/{p.nreg}.html.gz"
            stored = _store(sdir, rel, res.body)
            detail_status = "ok"
            append_row(
                manifest,
                _row(snapshot_id, dkey, issuer.code, url, res, "ok", rel, stored,
                     first=str(detail.period_start), last=str(detail.period_end), name=p.label),
            )  # fmt: skip
    # XBRL
    xbrl_status = ""
    xdone = done.get(xkey)
    if detail is not None and not detail.xbrl_guid:
        xbrl_status = "no_xbrl"
        if not (xdone and xdone["status"] == "no_xbrl"):
            append_row(
                manifest,
                _row(snapshot_id, xkey, issuer.code, "", Fetched("ok", None, b"", 0), "no_xbrl",
                     "", b"", name=p.label),
            )  # fmt: skip
            summary.no_xbrl += 1
    elif detail is not None:
        if xdone and xdone["status"] in DONE_STATUSES:
            summary.cached += 1
            xbrl_status = xdone["status"]
        else:
            xurl = XBRL_URL.format(guid=detail.xbrl_guid)
            summary.requested += 1
            res = client.request("GET", xurl)
            if res.status != "ok":
                fail(xkey, res, res.error)
                return
            if not res.body:
                # Observado (Elecnor 2012-S1): HTTP 200 con cuerpo vacío, reproducible. Es un
                # defecto de la fuente, no un bloqueo: estado definitivo, sin XBRL.
                append_row(
                    manifest,
                    _row(snapshot_id, xkey, issuer.code, xurl, res, "empty_xbrl", "", b"",
                         name=p.label, error="HTTP 200 con cuerpo vacío"),
                )  # fmt: skip
                xbrl_status = "empty_xbrl"
                summary.no_xbrl += 1
                _write_doc(docs_path, doc_state, p, issuer, detail, detail_status, xbrl_status)
                return
            try:
                scan = scan_xbrl(res.body)
            except IppParseError as exc:
                fail(xkey, Fetched("error", res.http_status, res.body, res.attempts), str(exc))
                return
            consecutive["n"] = 0
            rel = f"xbrl/{p.nreg}.xml.gz"
            stored = _store(sdir, rel, res.body)
            xbrl_status = "ok"
            append_row(
                manifest,
                _row(snapshot_id, xkey, issuer.code, xurl, res, "ok", rel, stored,
                     n_rows=scan.n_facts, first=str(detail.period_start),
                     last=str(detail.period_end), name=p.label),
            )  # fmt: skip
            summary.ok += 1
    _write_doc(docs_path, doc_state, p, issuer, detail, detail_status, xbrl_status)


__all__ = [
    "IppClient",
    "IppSettings",
    "RunAborted",
    "RunSummary",
    "download_snapshot",
    "snapshot_dir",
]
