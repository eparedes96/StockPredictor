"""Hallazgos de validación: qué nivel, qué tabla, cuántas filas y ejemplos concretos."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ERROR, WARNING, INFO = "error", "warning", "info"
LEVELS = ("L0", "L1", "L2", "L3", "L4", "L5")
LEVEL_NAMES = {
    "L0": "Paquete",
    "L1": "Esquema",
    "L2": "Integridad por tabla",
    "L3": "Coherencia entre tablas",
    "L4": "Point-in-time y saltos",
    "L5": "Aptitud",
}
MAX_EXAMPLES = 5


@dataclass
class Finding:
    level: str
    code: str
    severity: str
    table: str
    message: str
    count: int = 1
    examples: list[str] = field(default_factory=list)
    fix: str = ""

    def render(self) -> str:
        head = f"- **{self.code}** · `{self.table}` · {self.message}"
        if self.count > 1:
            head += f" [{self.count} caso(s)]"
        lines = [head] + [f"  - `{e}`" for e in self.examples[:MAX_EXAMPLES]]
        if self.fix:
            lines.append(f"  - Cómo corregirlo: {self.fix}")
        return "\n".join(lines)


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)  # cifras que L5 compara con umbrales

    def add(self, f: Finding | None) -> None:
        if f is not None:
            self.findings.append(f)

    def extend(self, fs: list[Finding]) -> None:
        self.findings.extend(fs)

    def of(self, severity: str | None = None, level: str | None = None) -> list[Finding]:
        return [
            f
            for f in self.findings
            if (severity is None or f.severity == severity) and (level is None or f.level == level)
        ]

    @property
    def errors(self) -> list[Finding]:
        return self.of(ERROR)

    def codes(self, severity: str | None = None) -> set[str]:
        return {f.code for f in self.of(severity)}

    def render(self) -> str:
        out = [
            f"Hallazgos: {len(self.of(ERROR))} error(es), {len(self.of(WARNING))} aviso(s), "
            f"{len(self.of(INFO))} informativo(s).",
            "",
        ]
        for lv in LEVELS:
            fs = self.of(level=lv)
            if not fs:
                continue
            out += [f"### {lv} · {LEVEL_NAMES[lv]}", ""]
            out += [f.render() for f in sorted(fs, key=lambda x: (x.severity != ERROR, x.code))]
            out.append("")
        return "\n".join(out)


def examples_from(values: list[object], limit: int = MAX_EXAMPLES) -> list[str]:
    return [str(v) for v in values[:limit]]
