"""Grounded CS-08 extraction implementing the synchronous CS-09 adapter."""

import json
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Literal

from counterspec_contracts import (
    ContractValidationError, ErrorCode, strict_json_loads, validate_provenance_sidecar, validate_spec,
)
from counterspec_contracts.schema import generate_provenance_schema, generate_specification_schema
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..analysis.adapters import AnalysisFailure, Deadline, Extraction
from ..analysis.service import MAX_PAYLOAD_BYTES
from ..interpretations import CSLSemanticValidator, apply_semantic_transformations
from ._prompt import AMBIGUITY_LABELS, SYSTEM, SYSTEM_PT_BR
from .provider import InvalidCompletion, StructuredProvider
from .pt_br import inspect_pt_br_source, numeric_normalizations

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
    _collapse_ast_union(envelope)
    interpretation = envelope["$defs"].get("Interpretation")
    if isinstance(interpretation, dict):
        decisions = interpretation.get("properties", {}).get("decisions")
        if isinstance(decisions, dict):
            decisions["description"] = (
                "Keys are exact declared ambiguity IDs; values are one of that ambiguity's declared options."
            )
    record = envelope["$defs"].get("ProvenanceRecord")
    if isinstance(record, dict):
        record["description"] = (
            "A public-safe link from a source fact to an AST location. Every record must set "
            "definition_id for a threshold/rate at a definition root, interpretation_id plus output "
            "for a condition, or a nonempty ast_path for another AST location."
        )
        ast_path = record.get("properties", {}).get("ast_path")
        if isinstance(ast_path, dict):
            for branch in ast_path.get("anyOf", []):
                if isinstance(branch, dict) and branch.get("type") == "array":
                    branch["minItems"] = 1
                    branch["description"] = (
                        "Nonempty path: first index selects a definition or interpretation-result root, "
                        "followed by child indexes."
                    )
    return envelope


def _collapse_ast_union(schema: dict) -> None:
    """Group the provider grammar while CS-01 and CS-04 remain authoritative.

    The full CSL schema repeats a 26-way recursive ``oneOf`` at every AST
    operand. Provider structured-output compilers can reject that expansion as
    too large. Group the operators by their required-field shape into one
    recursive 10-way union. Each branch keeps its operator enum, required
    fields, and closed object shape; ``validate_spec`` still enforces the exact
    per-operator contract before any CSL reaches the engine.
    """

    definitions = schema.get("$defs", {})
    node_defs = {
        name: definition
        for name, definition in definitions.items()
        if isinstance(definition, dict)
        and isinstance(definition.get("properties"), dict)
        and isinstance(definition["properties"].get("type"), dict)
        and isinstance(definition["properties"]["type"].get("const"), str)
    }
    if not node_defs:
        return

    groups: dict[tuple[tuple[str, ...], tuple[str, ...]], list[str]] = {}
    for name, definition in node_defs.items():
        shape = (tuple(sorted(definition["properties"])), tuple(sorted(definition.get("required", []))))
        groups.setdefault(shape, []).append(name)

    branches: list[dict] = []
    for (_properties, required), names in sorted(groups.items(), key=lambda item: item[1][0]):
        types = sorted(node_defs[name]["properties"]["type"]["const"] for name in names)
        merged: dict = {}
        for name in names:
            for prop, prop_schema in node_defs[name]["properties"].items():
                if prop != "type":
                    merged.setdefault(prop, prop_schema)
        type_set = set(types)
        if type_set == {"const"}:
            note = (
                "kind is int, decimal, or bool; int omits scale, decimal declares unit and scale, bool has neither. "
                "Scale a decimal constant to the operand it is compared with (for example, 8.4 at scale 2 is value 840)."
            )
        elif type_set == {"round"} or type_set <= {"floor", "ceil"}:
            note = "Preserves the argument's kind, unit, and scale."
        elif type_set == {"div_const"}:
            note = "Preserves the argument's kind and unit; target_scale sets the result scale."
        elif type_set <= {"neg", "abs", "not"}:
            note = "neg and abs take numeric operands; not takes a boolean."
        elif type_set == {"ite"}:
            note = "condition must be boolean; both arms must have identical kind, unit, and scale."
        elif type_set <= {"add", "sub", "min", "max", "and", "or", "implies", "xor", "eq", "neq", "gt", "gte", "lt", "lte"}:
            note = "Both operands must have identical kind, unit, and scale; boolean operators take booleans."
        else:
            note = "Use the required fields for the selected operator."
        branches.append({
            "type": "object",
            "description": f"CSL AST node ({', '.join(types)}). {note}",
            "properties": {"type": {"enum": types}, **merged},
            "required": list(required),
            "additionalProperties": False,
        })
    definitions["CslExpr"] = {"oneOf": branches}
    for name in node_defs:
        definitions.pop(name, None)

    def replace_union(node: object) -> None:
        if isinstance(node, dict):
            one_of = node.get("oneOf")
            if isinstance(one_of, list) and one_of and all(
                isinstance(branch, dict)
                and set(branch) == {"$ref"}
                and isinstance(branch["$ref"], str)
                and branch["$ref"].startswith("#/$defs/")
                and branch["$ref"].removeprefix("#/$defs/") in node_defs
                for branch in one_of
            ):
                node.clear()
                node["$ref"] = "#/$defs/CslExpr"
                return
            for value in node.values():
                replace_union(value)
        elif isinstance(node, list):
            for value in node:
                replace_union(value)

    replace_union(schema)


class _InvalidDraft(Exception):
    """Only fixed, server-authored repair hints are sent to the model."""


_CONTRACT_HINTS = {
    ErrorCode.INVALID_SCALE: (
        "Numeric constants use exact integer ticks: int constants omit scale, decimal constants declare "
        "scale, and bool constants have no unit or scale."
    ),
    ErrorCode.INVALID_UNIT: "Use compatible units; bool values are unitless and decimal constants declare a unit.",
    ErrorCode.MISSING_UNIT: "Numeric constants must declare a unit; bool constants are unitless.",
    ErrorCode.INVALID_DOMAIN: "Declare inclusive bounds within safe integers; bool inputs have no numeric bounds.",
    ErrorCode.INVALID_STEP: "Every step must be a positive safe integer.",
    ErrorCode.INVALID_DIVISOR: "Every divisor must be a positive safe integer.",
    ErrorCode.DIVISION_BY_ZERO: "Every divisor must be a positive safe integer.",
    ErrorCode.UNDEFINED_REFERENCE: "References must target declared inputs, outputs, definitions, evidence, or interpretations.",
    ErrorCode.UNDEFINED_INPUT: "Every referenced input must be declared in inputs.",
    ErrorCode.FORWARD_REFERENCE: "Definitions may reference only earlier definitions, never themselves or later ones.",
    ErrorCode.CYCLIC_REFERENCE: "References must point backward and must not form a cycle.",
    ErrorCode.DUPLICATE_IDENTIFIER: "Every identifier must be unique within its declared namespace.",
    ErrorCode.INVALID_OBSERVABLE: "Every observable must name a declared output.",
    ErrorCode.INVALID_AMBIGUITY: "Each ambiguity needs at least two distinct options and valid evidence.",
    ErrorCode.INVALID_INTERPRETATION: "Each candidate must compute every output and cover every declared ambiguity option.",
    ErrorCode.INCOMPATIBLE_OUTPUT_SCHEMA: "Every candidate must produce outputs compatible with the shared declarations.",
    ErrorCode.MISSING_FIELD: "Include every field required by the selected AST operator or object.",
    ErrorCode.UNKNOWN_OPERATOR: "Use only the AST operators listed in the CslExpr schema.",
    ErrorCode.UNKNOWN_FIELD: "Include only fields allowed by the schema for the selected object or operator.",
    ErrorCode.INVALID_TYPE: "Use matching operand types and compatible units/scales; comparisons produce booleans and boolean operators take booleans.",
    ErrorCode.INVALID_NUMBER: "Use exact JSON integers for numeric ticks; never use fractional numbers.",
    ErrorCode.OUT_OF_SAFE_INTEGER_RANGE: "Keep all numeric values within the safe integer range.",
    ErrorCode.RESOURCE_LIMIT: "Keep the response within the CSL size and collection limits.",
    ErrorCode.AST_TOO_DEEP: "Keep expressions shallow enough for the CSL AST depth limit.",
    ErrorCode.AST_TOO_LARGE: "Keep the expression tree within the CSL AST node limit.",
    ErrorCode.INVALID_ROUNDING_MODE: "Use only the rounding modes listed in the schema.",
    ErrorCode.INVALID_SPAN: "Quote nonempty exact source evidence and keep identifiers valid.",
    ErrorCode.EVIDENCE_QUOTE_MISMATCH: "Every evidence quote must occur exactly once verbatim in the original text.",
    ErrorCode.INVALID_PROVENANCE: (
        "Every provenance record must target a definition, an interpretation output, or an AST path, "
        "and must match the cited evidence value; cite every named numeric constant at its definition root."
    ),
}


def _issue_hint(issues) -> str:
    """Return a fixed, public-safe repair hint from the first validation issue code."""

    code = issues[0].code if issues else ErrorCode.INVALID_CONTRACT
    return _CONTRACT_HINTS.get(code, "Follow the CSL v1 contract exactly and correct the reported structural mismatch.")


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
    try:
        spec = validate_spec(draft)
    except ContractValidationError as exc:
        raise _InvalidDraft(_issue_hint(exc.issues)) from None
    if any(item.origin != "source" or item.text not in text or not item.text.strip() for item in spec.assumptions):
        raise _InvalidDraft("Live assumptions must be exact stated source context, with source origin.")
    for ambiguity in spec.ambiguities:
        if not any(ambiguity.id == label or ambiguity.id.startswith(label + "-") for label in AMBIGUITY_LABELS):
            raise _InvalidDraft("Use a supported CS-02 ambiguity category, or classify missing/unsupported facts.")
    decisions = {tuple(sorted(item.decisions.items())) for item in spec.interpretations}
    if len(decisions) != len(spec.interpretations) or any(
        {item.decisions[amb.id] for item in spec.interpretations} != set(amb.options) for amb in spec.ambiguities
    ):
        raise _InvalidDraft(
            "In each candidate, decisions must use each exact ambiguity ID as the key and cover every declared "
            "option; use one candidate per decision assignment and compute every output."
        )
    if spec.ambiguities and all(item.results == spec.interpretations[0].results for item in spec.interpretations):
        raise _InvalidDraft("Competing readings must change a result; otherwise return one explicit interpretation.")
    if isinstance(completion.provenance, dict):
        records = completion.provenance.get("records")
        if isinstance(records, list) and any(
            isinstance(record, dict) and record.get("ast_path") == [] for record in records
        ):
            raise _InvalidDraft(
                "Every ast_path must be nonempty; use definition_id, interpretation_id plus output, or omit the record."
            )
    try:
        provenance = None if completion.provenance is None else validate_provenance_sidecar(
            completion.provenance, spec,
        )
    except ContractValidationError:
        raise _InvalidDraft(
            "Every provenance record needs a valid target: definition_id, interpretation_id plus output, "
            "or ast_path, and must reference declared evidence, definitions, and interpretations."
        ) from None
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
        raise _InvalidDraft(_issue_hint(exc.issues)) from None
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

    def extract(self, text: str, *, deadline: Deadline, language: str = "en") -> Extraction:
        if language not in {"en", "pt-BR"}:
            raise AnalysisFailure("invalid_request", "Unsupported requirement language")
        if language == "pt-BR":
            inspection = inspect_pt_br_source(text)
            user_payload = {
                "requirements": text,
                "language": "pt-BR",
                "decimal_normalization": list(numeric_normalizations(inspection)),
            }
            system = SYSTEM_PT_BR
        else:
            user_payload = {"requirements": text}
            system = SYSTEM
        user = json.dumps(user_payload, ensure_ascii=True)
        repair = ""
        for _ in range(MAX_PROVIDER_ATTEMPTS):
            try:
                raw = self.provider.complete(system=system + repair, user=user, schema=_response_schema(),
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
