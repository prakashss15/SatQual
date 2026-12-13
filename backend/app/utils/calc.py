"""Traceable engineering calculation records: formula, substituted values, result, unit, assumption."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class CalcRecord:
    category: str
    name: str
    symbol: str
    formula: str
    substitution: str
    value: float
    unit: str
    assumption: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class CalcLog:
    records: list[CalcRecord] = field(default_factory=list)

    def add(self, category, name, symbol, formula, substitution, value, unit, assumption="") -> float:
        self.records.append(CalcRecord(category, name, symbol, formula, substitution, float(value), unit, assumption))
        return float(value)

    def as_list(self) -> list[dict]:
        return [r.as_dict() for r in self.records]


def fmt(x: float, sig: int = 5) -> str:
    """Compact engineering formatting used inside substitution strings."""
    if x == 0:
        return "0"
    ax = abs(x)
    if 1e-3 <= ax < 1e5:
        return f"{x:.{sig}g}"
    return f"{x:.{sig - 1}e}"
