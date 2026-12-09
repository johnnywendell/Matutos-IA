import re
from dataclasses import dataclass, field


def mentions(text, alias):
    return bool(re.search(r"(?<![\w.])" + re.escape(alias) + r"(?!\w|\.\w)", text, re.I))


@dataclass
class OperationalContext:
    capability: str = ""
    objective: str = ""
    pending: list = field(default_factory=list)
    completed: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    last_action: str = ""
    evidence: dict = field(default_factory=dict)
    search_field: str = ""
    recovery: dict = field(default_factory=dict)
    inspection_generation: int | None = None

    def begin(self, capability, objective, steps):
        self.capability, self.objective = capability, objective
        self.pending = list(steps)
        self.completed.clear()
        self.errors.clear()
        self.recovery.clear()
        self.evidence.clear()

    def record(self, name, result):
        self.last_action = name
        if result.get("ok") is False:
            self.errors[:] = [str(result.get("erro", "Operação falhou."))[:180]]
            return
        self.evidence = {key: result[key] for key in ("etapa", "captura", "arquivo", "sha256") if key in result}
        if "geracao" in result:
            self.inspection_generation = result["geracao"]
        if "campo" in result:
            self.search_field = result["campo"] or ""

    def snapshot(self):
        return {"capacidade": self.capability, "objetivo": self.objective,
                "pendentes": [step[2] for step in self.pending], "concluidas": self.completed,
                "ultima_acao": self.last_action, "ultima_inspecao": self.inspection_generation,
                "evidencia": self.evidence, "erros": self.errors, **({"recuperacao": self.recovery} if self.recovery else {})}
