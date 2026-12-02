"""Compuerta de entrada: nada entrena ni predice sin un veredicto vigente (ADR 0062, VI-6).

El veredicto (``verdict.json`` de ``validate-input``) debe ser del uso pedido, no ser NO_APTO,
venir de esta versión del validador, del contrato y de los umbrales, y corresponder al paquete
cuyo hash lleva. Si se da el directorio interim, el paquete debe declarar que lo derivó
(``source_interim_hash``): un veredicto de otro paquete no sirve. El resultado se guarda en cada
dataset y en cada run para poder auditar con qué datos validados se hizo.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from stockpredictor.intake import ingest
from stockpredictor.quality import input_spec as sp
from stockpredictor.validation import verdict as vd

LEGACY = "legacy_no_gate"


class GateError(RuntimeError):
    """La compuerta rechaza los datos. Salida de la CLI distinta de cero."""


@dataclass
class Gate:
    """Lo que se guarda en el manifiesto del dataset y en el run."""

    mode: str  # "verdict" | LEGACY
    use: str | None = None
    status: str | None = None
    labels: list[str] = field(default_factory=list)
    package_hash: str | None = None
    verdict_sha256: str | None = None
    validator_version: str | None = None
    contract_version: str | None = None
    thresholds_hash: str | None = None
    source_interim_hash: str | None = None
    profile_achieved: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


def legacy_gate() -> Gate:
    """Salida explícita para datos anteriores al contrato: queda anotada, no es silenciosa."""
    return Gate(mode=LEGACY)


def check_gate(
    verdict_path: Path,
    use: str,
    interim_hash: str | None = None,
    package_dir: Path | None = None,
    interim_source_package_hash: str | None = None,
) -> Gate:
    """Verifica el veredicto. ``package_dir`` es el paquete validado (junto al verdict.json por
    defecto)."""
    if not verdict_path.exists():
        raise GateError(f"no existe {verdict_path}; ejecuta `stockpredictor validate-input --out`")
    raw = verdict_path.read_bytes()
    v = json.loads(raw)
    if v.get("use") != use:
        raise GateError(f"el veredicto es de uso {v.get('use')!r}, se pide {use!r}")
    if v.get("status") not in vd.EXIT_CODE:
        raise GateError(f"estado de veredicto desconocido: {v.get('status')!r}")
    if v["status"] == vd.NO_APTO:
        raise GateError("veredicto NO_APTO: " + "; ".join(v.get("blocking", [])[:3]))
    if v.get("validator_version") != vd.VALIDATOR_VERSION:
        raise GateError("el veredicto es de otra versión del validador: vuelve a validar")
    if v.get("contract_version") != sp.INPUT_SCHEMA_VERSION:
        raise GateError("el veredicto es de otra versión del contrato: vuelve a validar")
    if v.get("thresholds_hash") != vd.thresholds_hash(sp.load_thresholds()):
        raise GateError("los umbrales han cambiado desde el veredicto: vuelve a validar")
    pkg = package_dir if package_dir is not None else verdict_path.parent
    mpath = pkg / "manifest.json"
    if not mpath.exists():
        raise GateError(f"no se encuentra el paquete validado en {pkg} (manifest.json)")
    manifest = json.loads(mpath.read_text(encoding="utf8"))
    if manifest.get("package_hash") != v.get("package_hash"):
        raise GateError("el paquete cambió después del veredicto (package_hash distinto)")
    outputs: dict[str, dict[str, Any]] = manifest.get("outputs", {})
    if ingest.compute_package_hash(manifest, outputs) != manifest.get("package_hash"):
        raise GateError("el paquete cambió después del veredicto (manifiesto editado)")
    for name, meta in sorted(outputs.items()):
        f = pkg / str(meta.get("file", f"{name}.parquet"))
        if not f.exists() or ingest.sha256_file(f) != meta.get("sha256"):
            raise GateError(f"el paquete cambió después del veredicto ({name} no coincide)")
    src = manifest.get("source_interim_hash")
    # dos sentidos: el paquete declara el interim del que salió (export-legacy-package) o el
    # interim declara el paquete del que salió (import-package)
    linked = (interim_hash is not None and src == interim_hash) or (
        interim_source_package_hash is not None
        and interim_source_package_hash == manifest.get("package_hash")
    )
    if interim_hash is not None and not linked:
        raise GateError(
            f"el interim {interim_hash} no deriva del paquete validado (el paquete declara "
            f"{src!r}); créalo con `import-package` o el paquete con `export-legacy-package`"
        )
    return Gate(
        mode="verdict",
        use=use,
        status=v["status"],
        labels=list(v.get("labels", [])),
        package_hash=v["package_hash"],
        verdict_sha256=hashlib.sha256(raw).hexdigest(),
        validator_version=v["validator_version"],
        contract_version=v["contract_version"],
        thresholds_hash=v["thresholds_hash"],
        source_interim_hash=src,
        profile_achieved=v.get("profile_achieved"),
    )


FUND_PROFILES = ("P-FUND", "P-VAL")


def check_fundamentals_gate(gate: Gate, fundamentals_manifest: dict[str, Any]) -> dict[str, Any]:
    """Los fundamentales solo entran si el veredicto alcanzó P-FUND (o más) y el interim de
    fundamentales deriva del mismo paquete validado (``import-package``). Con ``--legacy-no-gate``
    no se exige nada, pero queda anotado. Devuelve lo que se guarda en el manifiesto."""
    if gate.mode == LEGACY:
        return {"mode": LEGACY}
    if gate.profile_achieved not in FUND_PROFILES:
        raise GateError(
            f"el veredicto alcanza el perfil {gate.profile_achieved!r}; los fundamentales exigen "
            f"P-FUND: valida un paquete con fundamentals_reported (--profile P-FUND)"
        )
    src = fundamentals_manifest.get("source_package_hash")
    if src != gate.package_hash:
        raise GateError(
            f"el interim de fundamentales no deriva del paquete validado (declara {src!r}, el "
            f"veredicto es de {gate.package_hash!r}); créalo con `import-package`"
        )
    return {
        "mode": "verdict",
        "package_hash": gate.package_hash,
        "profile_achieved": gate.profile_achieved,
        "verdict_sha256": gate.verdict_sha256,
    }


VAL_PROFILES = ("P-VAL",)


def check_valuation_gate(gate: Gate, valuation_manifest: dict[str, Any]) -> dict[str, Any]:
    """Las valoraciones solo entran si el veredicto alcanzó P-VAL y el interim de valoraciones
    deriva del mismo paquete validado (``import-package``). Con ``--legacy-no-gate`` no se exige
    nada, pero queda anotado (ADR 0065). Devuelve lo que se guarda en el manifiesto."""
    if gate.mode == LEGACY:
        return {"mode": LEGACY}
    if gate.profile_achieved not in VAL_PROFILES:
        raise GateError(
            f"el veredicto alcanza el perfil {gate.profile_achieved!r}; las valoraciones exigen "
            f"P-VAL: valida un paquete con shares_outstanding y verification_points "
            f"(--profile P-VAL)"
        )
    src = valuation_manifest.get("source_package_hash")
    if src != gate.package_hash:
        raise GateError(
            f"el interim de valoraciones no deriva del paquete validado (declara {src!r}, el "
            f"veredicto es de {gate.package_hash!r}); créalo con `import-package`"
        )
    return {
        "mode": "verdict",
        "package_hash": gate.package_hash,
        "profile_achieved": gate.profile_achieved,
        "verdict_sha256": gate.verdict_sha256,
    }
