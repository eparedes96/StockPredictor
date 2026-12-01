"""Problemas detectados al leer un paquete, con el detalle que necesita quien carga a mano."""

from __future__ import annotations

from dataclasses import dataclass, field

ERROR, WARNING = "error", "warning"
MAX_EXAMPLES = 5


@dataclass
class Issue:
    """Un problema agregado: mismo fichero, columna y código; con las primeras filas afectadas."""

    code: str
    severity: str
    file: str
    message: str
    fix: str
    column: str | None = None
    count: int = 1
    examples: list[tuple[int, str]] = field(default_factory=list)  # (fila del fichero, valor visto)

    def render(self) -> str:
        where = self.file + (f", columna `{self.column}`" if self.column else "")
        out = [f"- **{self.code}** ({where}): {self.message}"]
        if self.count > 1 or self.examples:
            out[0] += f" [{self.count} fila(s)]"
        for row, value in self.examples[:MAX_EXAMPLES]:
            out.append(f"  - fila {row}: `{value}`")
        out.append(f"  - Cómo corregirlo: {self.fix}")
        return "\n".join(out)


class IntakeError(ValueError):
    """El paquete tiene errores; ``issues`` los lista."""

    def __init__(self, issues: list[Issue]) -> None:
        self.issues = issues
        super().__init__(f"{sum(i.severity == ERROR for i in issues)} error(es) en el paquete")


def has_errors(issues: list[Issue]) -> bool:
    return any(i.severity == ERROR for i in issues)
