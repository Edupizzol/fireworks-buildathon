"""Grounded CS-08 extraction implementing the synchronous CS-09 adapter."""

import json
import logging
from dataclasses import dataclass
from functools import cache
from time import monotonic_ns
from typing import Annotated, Literal

from counterspec_contracts import (
    ContractValidationError, ErrorCode, strict_json_loads, validate_provenance_sidecar, validate_spec,
)
from counterspec_contracts.schema import generate_provenance_schema, generate_specification_schema
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..analysis.adapters import AnalysisFailure, Deadline, Extraction
from ..analysis.service import MAX_PAYLOAD_BYTES
from ..interpretations import CSLSemanticValidator, apply_semantic_transformations
from ._boundary import boundary_conflict
from ._numeric_notation import numeric_notation
from ._prompt import AMBIGUITY_LABELS, PROMPT_VERSION, SYSTEM, SYSTEM_PT_BR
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
    for name in ("InputDecl", "OutputDecl"):
        _constrain_numeric_metadata(definitions[name])
    for branch in definitions["CslExpr"]["oneOf"]:
        if branch["properties"]["type"]["enum"] == ["const"]:
            _constrain_numeric_metadata(branch)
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
            "definition_id for a threshold/rate at a definition root (threshold: the exact numeric const; "
            "rate: ratio const or exact div_const of mul_const), interpretation_id plus output "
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


def _constrain_numeric_metadata(node: dict) -> None:
    """Express kind/scale dependencies in the inference grammar, not the CSL wire schema."""
    props = node["properties"]
    def nonnull(key: str) -> dict:
        return next(option for option in props[key]["anyOf"] if option.get("type") != "null")

    branches = []
    for kind in ("int", "decimal", "bool"):
        properties = {
            "kind": {"type": "string", "enum": [kind]},
            "unit": {"type": "null"} if kind == "bool" else nonnull("unit"),
            "scale": nonnull("scale") if kind == "decimal" else {"type": "null"},
        }
        required = ["kind"]
        if kind != "bool":
            required.append("unit")
        if kind == "decimal":
            required.append("scale")
        if "value" in props:
            value_type = "boolean" if kind == "bool" else "integer"
            properties["value"] = next(option for option in props["value"]["anyOf"]
                                       if option.get("type") == value_type)
        branches.append({"properties": properties, "required": required})
    node["anyOf"] = branches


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


_LOG = logging.getLogger(__name__)
_REMEDIATION = {
    "EXPLICIT_BOUNDARY_CONFLICT": (
        "Keep every explicitly settled equality case fixed in all candidates. Use strict wording strictly, "
        "including under reversed operands and complementary predicates. Do not vary the comparator to "
        "represent uncertainty about the amount being compared. Preserve only source-supported choices."
    ),
    "INCOMPLETE_COMPLETION": "Return one complete JSON document matching the extraction schema.",
    "INVALID_JSON": "Return strict JSON with unique keys and exact integer literals, never floats.",
    "INVALID_COMPLETION_SCHEMA": "Include every required envelope field with its prescribed type and status.",
    "INVALID_SOURCE_EVIDENCE": "Use nonempty, uniquely occurring verbatim quotes with only id and quote; omit source.",
    "INVALID_CSL_STRUCTURE": "Use the exact CSL node shapes, limits and declared references.",
    "INVALID_TYPE_OR_UNIT": "Match operand and output kinds, units and scales; check division target_scale and round step in ticks.",
    "MISSING_NUMERIC_PROVENANCE": (
        "Cite every named numeric constant with a threshold or rate link at its definition root. "
        "Name only source-backed literals; inline justified structural arithmetic identities. "
        "Use integer minor units for stated cents and exact dimensionless ratios for percentage literals."
    ),
    "INVALID_PROVENANCE_TARGET": (
        "Every ast_path must be nonempty. Rebuild provenance with only the required links: "
        "one threshold or rate record per named numeric literal with its existing definition_id and "
        "one exact evidence_id. Omit unused target fields, ast_path, and optional records."
    ),
    "INVALID_NUMERIC_PROVENANCE": (
        "Check exact values, unit and scale against the evidence. Convert quoted major units to minor "
        "units only once; a threshold must target the exact value in the quoted currency, not a ratio. "
        "Link each named threshold or fee directly to its literal quote, not a computed expression."
    ),
    "INVALID_THRESHOLD_TARGET": (
        "A threshold or fee link must select the numeric const itself, not the comparison, "
        "conditional, arithmetic expression or result that uses it. Define each explicit fact "
        "as a separate literal and cite it using definition_id and the exact source quote."
    ),
    "INVALID_RATE_PROVENANCE": (
        "Rate evidence must cite the source percentage and target its exact dimensionless ratio "
        "or its amount-times-numerator divided by denominator calculation. Do not divide a standalone "
        "integer percent numeral, which rounds the ratio to zero, or use a complementary rate."
    ),
    "INVALID_AMBIGUITY_COVERAGE": (
        "Use the supported taxonomy IDs. Give each candidate one option per exact ambiguity ID; "
        "cover all options with distinct assignments and compute every output."
    ),
    "INVALID_ASSUMPTION": "Use only exact stated source context, with origin source; do not guess missing facts.",
    "INVALID_SEMANTICS": "Correct the CSL semantic constraints without changing the source rules.",
}


class _InvalidDraft(Exception):
    """Only fixed codes and catalogued instructions cross into repair or logs."""

    def __init__(self, code: str, *, issue: ErrorCode | None = None, related: tuple[str, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.issue = issue
        self.related = related
        self.completion_status = "unknown"

    def repair(self) -> str:
        detail = _CONTRACT_HINTS.get(self.issue, "")
        return (f"\nRepair [{self.code}] from the original requirements only. "
                "Preserve every defensible source-backed reading; do not drop candidates to avoid validation. "
                f"{_REMEDIATION[self.code]} {detail}").rstrip() + "".join(
            f" [{stage}] {_REMEDIATION[stage]}" for stage in self.related
        )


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


def _issue_stage(issue, *, semantic: bool) -> str:
    code = issue.code if issue else ErrorCode.INVALID_CONTRACT
    if semantic and code == ErrorCode.INVALID_PROVENANCE:
        relation = issue.details.get("relation")
        if relation == "threshold":
            stage = ("INVALID_THRESHOLD_TARGET" if issue.details.get("target_shape") == "invalid"
                     else "INVALID_NUMERIC_PROVENANCE")
        elif relation == "rate":
            stage = "INVALID_RATE_PROVENANCE"
        else:
            stage = "INVALID_PROVENANCE_TARGET"
    elif code in {ErrorCode.INVALID_TYPE, ErrorCode.INVALID_SCALE, ErrorCode.INVALID_UNIT,
                  ErrorCode.MISSING_UNIT, ErrorCode.INCOMPATIBLE_OUTPUT_SCHEMA}:
        stage = "INVALID_TYPE_OR_UNIT"
    elif code in {ErrorCode.INVALID_AMBIGUITY, ErrorCode.INVALID_INTERPRETATION}:
        stage = "INVALID_AMBIGUITY_COVERAGE"
    else:
        stage = "INVALID_SEMANTICS" if semantic else "INVALID_CSL_STRUCTURE"
    return stage


def _contract_rejection(issues, *, semantic: bool = False) -> _InvalidDraft:
    first = issues[0] if issues else None
    stage = _issue_stage(first, semantic=semantic)
    related = tuple(dict.fromkeys(_issue_stage(issue, semantic=semantic) for issue in issues[1:16]))
    return _InvalidDraft(stage, issue=first.code if first else None,
                         related=tuple(s for s in related if s != stage)[:2])


def _ground(text: str, draft: dict) -> None:
    if "source" in draft or not isinstance(draft.get("source_evidence"), list) or not draft["source_evidence"]:
        raise _InvalidDraft("INVALID_SOURCE_EVIDENCE")
    for item in draft["source_evidence"]:
        if not isinstance(item, dict) or set(item) != {"id", "quote"}:
            raise _InvalidDraft("INVALID_SOURCE_EVIDENCE")
        quote = item["quote"]
        start = text.find(quote) if isinstance(quote, str) and quote.strip() else -1
        if start == -1 or text.find(quote, start + 1) != -1:
            raise _InvalidDraft("INVALID_SOURCE_EVIDENCE")
        item.update(start=start, end=start + len(quote))
    draft["source"] = text


def _validate(raw: str, text: str, validator: CSLSemanticValidator, deadline: Deadline) -> Extraction:
    try:
        if len(raw.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise _InvalidDraft("INVALID_COMPLETION_SCHEMA")
        decoded = strict_json_loads(raw)
    except ContractValidationError as exc:
        raise _InvalidDraft("INVALID_JSON", issue=exc.issues[0].code if exc.issues else None) from None
    except UnicodeError:
        raise _InvalidDraft("INVALID_JSON") from None
    try:
        completion = _Completion.model_validate(decoded)
    except ValidationError:
        raise _InvalidDraft("INVALID_COMPLETION_SCHEMA") from None
    try:
        return _validate_completion(completion, text, validator, deadline)
    except _InvalidDraft as exc:
        exc.completion_status = completion.status
        raise
    except UnicodeError:
        failure = _InvalidDraft("INVALID_JSON")
        failure.completion_status = completion.status
        raise failure from None


def _validate_completion(
    completion: _Completion, text: str, validator: CSLSemanticValidator, deadline: Deadline,
) -> Extraction:
    draft = completion.specification
    facts = tuple(fact.strip() for fact in completion.missing_facts)
    if completion.status != "ok":
        if draft is not None or completion.provenance is not None:
            raise _InvalidDraft("INVALID_COMPLETION_SCHEMA")
        if completion.status == "missing_facts" and facts and all(facts):
            for fact in facts:
                fact.encode("utf-8")  # Reject escaped lone surrogates as malformed model output.
            raise AnalysisFailure("missing_facts", "Required specification facts are missing",
                                  dependency="extraction", missing_facts=facts)
        if completion.status == "unsupported_specification" and not facts:
            raise AnalysisFailure("unsupported_specification", "Requirements cannot be represented in CSL v1",
                                  dependency="extraction")
        raise _InvalidDraft("INVALID_COMPLETION_SCHEMA")
    if draft is None or facts:
        raise _InvalidDraft("INVALID_COMPLETION_SCHEMA")
    _ground(text, draft)
    try:
        spec = validate_spec(draft)
    except ContractValidationError as exc:
        raise _contract_rejection(exc.issues) from None
    if any(item.origin != "source" or item.text not in text or not item.text.strip() for item in spec.assumptions):
        raise _InvalidDraft("INVALID_ASSUMPTION")
    for ambiguity in spec.ambiguities:
        if not any(ambiguity.id == label or ambiguity.id.startswith(label + "-") for label in AMBIGUITY_LABELS):
            raise _InvalidDraft("INVALID_AMBIGUITY_COVERAGE")
    decisions = {tuple(sorted(item.decisions.items())) for item in spec.interpretations}
    if len(decisions) != len(spec.interpretations) or any(
        {item.decisions[amb.id] for item in spec.interpretations} != set(amb.options) for amb in spec.ambiguities
    ):
        raise _InvalidDraft("INVALID_AMBIGUITY_COVERAGE")
    if spec.ambiguities and all(item.results == spec.interpretations[0].results for item in spec.interpretations):
        raise _InvalidDraft("INVALID_AMBIGUITY_COVERAGE")
    if isinstance(completion.provenance, dict):
        records = completion.provenance.get("records")
        if isinstance(records, list) and any(
            isinstance(record, dict) and record.get("ast_path") == [] for record in records
        ):
            raise _InvalidDraft("INVALID_PROVENANCE_TARGET")
    try:
        provenance = None if completion.provenance is None else validate_provenance_sidecar(
            completion.provenance, spec,
        )
    except ContractValidationError:
        raise _InvalidDraft("INVALID_PROVENANCE_TARGET") from None
    # Verify actual numeric claims through CS-04, not just source substring matching.
    # Keep this fail-closed: aliases and reuse in other expressions never exempt a named literal.
    numeric_definitions = {d.id for d in spec.definitions if d.expr.type == "const" and d.expr.kind != "bool"}
    cited_definitions = {r.definition_id for r in provenance.records
                         if r.kind in {"threshold", "rate"} and not r.ast_path} if provenance else set()
    if not numeric_definitions <= cited_definitions:
        raise _InvalidDraft("MISSING_NUMERIC_PROVENANCE")
    try:
        checked = validator.validate(spec, provenance=provenance, deadline=deadline)
    except AnalysisFailure as exc:
        if exc.code != "invalid_specification":
            raise
        raise _contract_rejection(exc.issues, semantic=True) from None
    if boundary_conflict(checked.specification, checked.provenance):
        raise _InvalidDraft("EXPLICIT_BOUNDARY_CONFLICT")
    return Extraction(checked.specification.to_json(indent=None),
                      checked.provenance.model_dump_json(exclude_none=True) if checked.provenance else None,
                      checked.limitations)


def _supplement_simple_boundary(checked: Extraction, deadline: Deadline) -> Extraction:
    """Keep the existing cutoff fallback only for an isolated comparator."""
    spec = validate_spec(checked.specification_json)
    if spec.ambiguities or len(spec.interpretations) != 1 or len(spec.outputs) != 1:
        return checked
    definitions = {item.id: item.expr for item in spec.definitions}

    def resolve(node):
        while node.type == "ref":
            node = definitions[node.id]  # The validated contract bounds the acyclic reference chain.
        return node

    expr = resolve(next(iter(spec.interpretations[0].results.values())))
    if expr.type not in {"gt", "gte", "lt", "lte"} or {
        resolve(expr.left).type, resolve(expr.right).type,
    } != {"var", "const"}:
        return checked
    transformed = apply_semantic_transformations(spec, categories=frozenset({"boundary_inclusion"}))
    if not transformed.candidates:
        return checked
    deadline.require_time()
    provenance = (validate_provenance_sidecar(checked.provenance_json, transformed.specification)
                  if checked.provenance_json is not None else None)
    if boundary_conflict(transformed.specification, provenance):
        raise _InvalidDraft("EXPLICIT_BOUNDARY_CONFLICT")
    return Extraction(transformed.specification.to_json(indent=None), checked.provenance_json,
                      (*checked.limitations, *transformed.limitations))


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
        if hints := numeric_notation(text):
            user_payload["numeric_notation"] = hints
        user = json.dumps(user_payload, ensure_ascii=True)
        repair = ""
        for attempt in range(1, MAX_PROVIDER_ATTEMPTS + 1):
            start = monotonic_ns()
            status = "unknown"
            stage = "provider"
            outcome = "internal_error"
            issue = None
            retry = False
            try:
                raw = self.provider.complete(system=system + repair, user=user, schema=_response_schema(),
                                             timeout_ms=min(self.attempt_timeout_ms, deadline.require_time()))
                stage = "validation"
                deadline.require_time()
                checked = _validate(raw, text, self.validator, deadline)
                status = "ok"
                stage = "boundary_supplement"
                checked = _supplement_simple_boundary(checked, deadline)
                deadline.require_time()
                outcome = "accepted"
                return checked
            except TimeoutError:
                outcome = "timeout"
                raise AnalysisFailure("timeout", "Inference timed out", dependency="extraction") from None
            except AnalysisFailure as exc:
                outcome = exc.code
                if exc.code in {"missing_facts", "unsupported_specification"}:
                    status = exc.code
                if exc.code == "timeout":
                    raise AnalysisFailure("timeout", "Extraction deadline exhausted", dependency="extraction") from None
                raise
            except (InvalidCompletion, _InvalidDraft, ContractValidationError, ValidationError, UnicodeError) as exc:
                failure = (exc if isinstance(exc, _InvalidDraft) else
                           _InvalidDraft("INCOMPLETE_COMPLETION" if isinstance(exc, InvalidCompletion)
                                         else "INVALID_SEMANTICS"))
                if status == "unknown":
                    status = failure.completion_status
                outcome = failure.code
                issue = failure.issue
                retry = attempt < MAX_PROVIDER_ATTEMPTS
                repair = failure.repair()
            finally:
                _LOG.log(
                    logging.INFO if outcome in {"accepted", "missing_facts", "unsupported_specification"}
                    else logging.WARNING,
                    "extraction_attempt version=%s stage=%s outcome=%s issue=%s attempt=%d "
                    "elapsed_ms=%d repair=%s retry=%s completion_status=%s final=%s",
                    PROMPT_VERSION, stage, outcome, issue.value if issue else "none", attempt,
                    (monotonic_ns() - start) // 1_000_000, attempt > 1, retry, status, not retry,
                )
        raise AnalysisFailure("dependency_failure", "Inference returned invalid CSL after one repair attempt",
                              dependency="extraction")
