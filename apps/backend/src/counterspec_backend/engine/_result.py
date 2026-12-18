"""Typed results and the JSON-compatible serialization boundary."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from counterspec_contracts import PrimitiveKind, ValidationIssue


@dataclass(frozen=True, slots=True)
class Value:
    kind: PrimitiveKind
    value: int | bool
    unit: str | None = None
    scale: int | None = None

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {"kind": self.kind, "value": self.value}
        if self.unit is not None:
            payload["unit"] = self.unit
        if self.scale is not None:
            payload["scale"] = self.scale
        return payload


@dataclass(frozen=True, slots=True)
class TraceStep:
    path: str
    op: str
    result: Value
    selected: Literal["then_expr", "else_expr"] | None = None
    short_circuit: bool = False
    reference: str | None = None
    cached: bool = False

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {"path": self.path, "op": self.op, "result": self.result.to_payload()}
        if self.selected is not None:
            payload["selected"] = self.selected
        if self.short_circuit:
            payload["short_circuit"] = True
        if self.reference is not None:
            payload.update(reference=self.reference, cached=self.cached)
        return payload


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    interpretation_id: str
    outputs: Mapping[str, Value]
    observables: tuple[str, ...]
    trace: tuple[TraceStep, ...]

    def to_payload(self) -> dict[str, object]:
        return {
            "interpretation_id": self.interpretation_id,
            "outputs": {name: value.to_payload() for name, value in self.outputs.items()},
            "observables": list(self.observables),
            "trace": [step.to_payload() for step in self.trace],
        }


class EvaluationError(ValueError):
    """The first concrete evaluation failure; no partial result is returned."""

    def __init__(self, issue: ValidationIssue):
        self.issue = issue
        super().__init__(f"{issue.code.value} at {issue.path}: {issue.message}")

    def to_payload(self) -> dict[str, object]:
        return {"error": "evaluation_failed", "issues": [self.issue.to_json()]}
