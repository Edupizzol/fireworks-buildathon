"""Grounded CS-08 extraction implementing the synchronous CS-09 adapter."""

import json
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Literal

from counterspec_contracts import (
    ContractValidationError, strict_json_loads, validate_provenance_sidecar, validate_spec,
)
from counterspec_contracts.schema import generate_provenance_schema, generate_specification_schema
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..analysis.adapters import AnalysisFailure, Deadline, Extraction
from ..analysis.service import MAX_PAYLOAD_BYTES
from ..interpretations import CSLSemanticValidator, apply_semantic_transformations
from ._prompt import AMBIGUITY_LABELS, SYSTEM
from .provider import InvalidCompletion, StructuredProvider

DEFAULT_ATTEMPT_TIMEOUT_MS = 20_000
DEFAULT_ANALYZE_TIMEOUT_MS = 45_000
MAX_PROVIDER_ATTEMPTS = 2  # One initial structured call plus at most one repair.


class _Completion(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    status: Literal["ok", "missing_facts", "unsupported_specification"]
    specification: dict | None
    provenance: dict | None
    missing_facts: Annotated[list[Annotated[str, Field(min_length=1, max_length=300)]], Field(max_length=8)]


@cache
def _response_schema() -> dict:
    envelope = _Completion.model_json_schema()
    definitions = envelope.setdefault("$defs", {})
    for field, generate in (("specification", generate_specification_schema), ("provenance", generate_provenance_schema)):
        schema = generate()
        if field == "specification":
            # Trusted source and exact offsets are constructed on the server.
            schema["properties"].pop("source")
            schema["required"].remove("source")
            evidence = schema["$defs"]["SourceEvidence"]
            for key in ("start", "end"):
                evidence["properties"].pop(key)
                evidence["required"].remove(key)
        definitions.update(schema.pop("$defs"))
        schema.pop("$schema")
        schema.pop("$id")
        definitions[field] = schema
        envelope["properties"][field] = {"anyOf": [{"$ref": f"#/$defs/{field}"}, {"type": "null"}]}
    # Fireworks documents typed additionalProperties, but not patternProperties.
    # CS-01 remains authoritative for identifier key syntax and size constraints.
    def portable(node):
        if isinstance(node, dict):
            node.pop("discriminator", None)  # oneOf and each node's literal tag suffice
            if "patternProperties" in node:
                node["additionalProperties"], = node.pop("patternProperties").values()
                node.pop("propertyNames", None)
            for value in node.values():
                portable(value)
        elif isinstance(node, list):
            for value in node:
                portable(value)

    portable(envelope)
    return envelope


class _InvalidDraft(Exception):
    """Only fixed, server-authored repair hints are sent to the model."""


def _ground(text: str, draft: dict) -> None:
    if "source" in draft or not isinstance(draft.get("source_evidence"), list) or not draft["source_evidence"]:
        raise _InvalidDraft("Omit source and supply nonempty exact source evidence quotes.")
    for item in draft["source_evidence"]:
        if not isinstance(item, dict) or set(item) != {"id", "quote"}:
            raise _InvalidDraft("Evidence must contain only id and quote; the server sets offsets.")
        quote = item["quote"]
        start = text.find(quote) if isinstance(quote, str) and quote.strip() else -1
        if start == -1 or text.find(quote, start + 1) != -1:
            raise _InvalidDraft("Every evidence quote must occur exactly once verbatim in the original text.")
        item.update(start=start, end=start + len(quote))
    draft["source"] = text


def _validate(raw: str, text: str, validator: CSLSemanticValidator, deadline: Deadline) -> Extraction:
    if len(raw.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise _InvalidDraft("Keep the response within the CSL size limits.")
    completion = _Completion.model_validate(strict_json_loads(raw))
    draft = completion.specification
    facts = tuple(fact.strip() for fact in completion.missing_facts)
    if completion.status != "ok":
        if draft is not None or completion.provenance is not None:
            raise _InvalidDraft("A non-ok response must not contain a specification or provenance.")
        if completion.status == "missing_facts" and facts and all(facts):
            for fact in facts:
                fact.encode("utf-8")  # Reject escaped lone surrogates as malformed model output.
            raise AnalysisFailure("missing_facts", "Required specification facts are missing",
                                  dependency="extraction", missing_facts=facts)
        if completion.status == "unsupported_specification" and not facts:
            raise AnalysisFailure("unsupported_specification", "Requirements cannot be represented in CSL v1",
                                  dependency="extraction")
        raise _InvalidDraft("Supply missing_facts only for missing_facts status, with nonblank questions.")
    if draft is None or facts:
        raise _InvalidDraft("An ok response requires a specification and an empty missing_facts array.")
    _ground(text, draft)
    spec = validate_spec(draft)
    if any(item.origin != "source" or item.text not in text or not item.text.strip() for item in spec.assumptions):
        raise _InvalidDraft("Live assumptions must be exact stated source context, with source origin.")
    for ambiguity in spec.ambiguities:
        if not any(ambiguity.id == label or ambiguity.id.startswith(label + "-") for label in AMBIGUITY_LABELS):
            raise _InvalidDraft("Use a supported CS-02 ambiguity category, or classify missing/unsupported facts.")
    decisions = {tuple(sorted(item.decisions.items())) for item in spec.interpretations}
    if len(decisions) != len(spec.interpretations) or any(
        {item.decisions[amb.id] for item in spec.interpretations} != set(amb.options) for amb in spec.ambiguities
    ):
        raise _InvalidDraft("Use one candidate per decision assignment and cover all declared options.")
    if spec.ambiguities and all(item.results == spec.interpretations[0].results for item in spec.interpretations):
        raise _InvalidDraft("Competing readings must change a result; otherwise return one explicit interpretation.")
    provenance = None if completion.provenance is None else validate_provenance_sidecar(completion.provenance, spec)
    # Verify actual numeric claims through CS-04, not just source substring matching.
    numeric_definitions = {d.id for d in spec.definitions if d.expr.type == "const" and d.expr.kind != "bool"}
    cited_definitions = {r.definition_id for r in provenance.records
                         if r.kind in {"threshold", "rate"} and not r.ast_path} if provenance else set()
    if not numeric_definitions <= cited_definitions:
        raise _InvalidDraft("Cite every named numeric constant with a threshold or rate link at its definition root.")
    try:
        checked = validator.validate(spec, provenance=provenance, deadline=deadline)
    except AnalysisFailure as exc:
        if exc.code != "invalid_specification":
            raise
        raise _InvalidDraft("Correct CSL expression types, units, scales, and provenance targets or values.") from None
    return Extraction(checked.specification.to_json(indent=None),
                      checked.provenance.model_dump_json(exclude_none=True) if checked.provenance else None,
                      checked.limitations)


def _apply_semantic_transformations(checked: Extraction, deadline: Deadline) -> Extraction:
    """Add deterministic alternatives without mutating the extracted AST."""

    specification = validate_spec(checked.specification_json)
    transformed = apply_semantic_transformations(specification)
    if not transformed.candidates:
        return checked
    deadline.require_time()
    if checked.provenance_json is not None:
        validate_provenance_sidecar(checked.provenance_json, transformed.specification)
    return Extraction(
        transformed.specification.to_json(indent=None),
        checked.provenance_json,
        (*checked.limitations, *transformed.limitations),
    )


@dataclass(frozen=True, slots=True)
class LiveExtractor:
    provider: StructuredProvider
    validator: CSLSemanticValidator
    attempt_timeout_ms: int = DEFAULT_ATTEMPT_TIMEOUT_MS

    def extract(self, text: str, *, deadline: Deadline) -> Extraction:
        user = json.dumps({"requirements": text}, ensure_ascii=True)
        repair = ""
        for _ in range(MAX_PROVIDER_ATTEMPTS):
            try:
                raw = self.provider.complete(system=SYSTEM + repair, user=user, schema=_response_schema(),
                                             timeout_ms=min(self.attempt_timeout_ms, deadline.require_time()))
                deadline.require_time()
                checked = _validate(raw, text, self.validator, deadline)
                checked = _apply_semantic_transformations(checked, deadline)
                deadline.require_time()
                return checked
            except TimeoutError:
                raise AnalysisFailure("timeout", "Inference timed out", dependency="extraction") from None
            except AnalysisFailure as exc:
                if exc.code == "timeout":
                    raise AnalysisFailure("timeout", "Extraction deadline exhausted", dependency="extraction") from None
                raise
            except _InvalidDraft as exc:
                hint = str(exc)
            except (ContractValidationError, ValidationError, InvalidCompletion, UnicodeError):
                hint = "Return a complete JSON document matching the extraction schema and CSL constraints."
            repair = "\nRepair the previous invalid extraction from the original requirements only. " + hint
        raise AnalysisFailure("dependency_failure", "Inference returned invalid CSL after one repair attempt",
                              dependency="extraction")
