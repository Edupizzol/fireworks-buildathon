"""Browser CI only: replace inference completions, not the extraction pipeline."""

import json
from dataclasses import replace
from pathlib import Path

from counterspec_backend.analysis.adapters import AnalysisFailure
from counterspec_backend.api.main import create_app
from counterspec_backend.extraction import LiveExtractor

PROMPTS = json.loads(Path(__file__).with_name("workflow_cases.json").read_text())
MISSING = "Return free_delivery when the basket qualifies; the cutoff is not specified."
OUTAGE = "Synthetic provider outage."
SINGLE = ("An inventory `stock` is an integer number of units from 0 to 500 units inclusive. "
          "Return the Boolean `reorder` when stock is strictly below 25 units.")


def single(text):
    """One explicit reading and no ambiguity: the analysis has nothing to compare."""
    return {
        "status": "ok", "missing_facts": [],
        "specification": {
            "csl_version": "csl/1", "inputs": {"stock": {"kind": "int", "unit": "unit"}},
            "domains": {"stock": {"min": 0, "max": 500}}, "outputs": {"reorder": {"kind": "bool"}},
            "observables": ["reorder"], "assumptions": [], "ambiguities": [],
            "source_evidence": [{"id": "policy", "quote": text}],
            "definitions": [{"id": "cutoff", "expr": {"type": "const", "kind": "int", "unit": "unit", "value": 25}}],
            "interpretations": [{"id": "explicit", "decisions": {}, "results": {
                "reorder": {"type": "lt", "left": {"type": "var", "name": "stock"}, "right": {"type": "ref", "id": "cutoff"}},
            }}],
        },
        "provenance": {"csl_version": "csl/1", "records": [
            {"id": "threshold", "kind": "threshold", "definition_id": "cutoff", "evidence_id": "policy"},
        ]},
    }


def draft(text, *, variable, output, decl, upper, cutoff, category, readings, definitions=()):
    return {
        "status": "ok", "missing_facts": [],
        "specification": {
            "csl_version": "csl/1", "inputs": {variable: decl}, "domains": {variable: {"min": 0, "max": upper}},
            "outputs": {output: {"kind": "bool"}}, "observables": [output], "assumptions": [],
            "source_evidence": [{"id": "policy", "quote": text}],
            "ambiguities": [{"id": category, "options": list(readings), "evidence": ["policy"]}],
            "definitions": [{"id": "cutoff", "expr": {"type": "const", **decl, "value": cutoff}}, *definitions],
            "interpretations": [
                {"id": option, "decisions": {category: option}, "results": {
                    output: {"type": op, "left": lhs, "right": {"type": "ref", "id": "cutoff"}},
                }} for option, (op, lhs) in readings.items()
            ],
        },
        "provenance": {"csl_version": "csl/1", "records": [
            {"id": "threshold", "kind": "threshold", "definition_id": "cutoff", "evidence_id": "policy"},
        ]},
    }


class DeterministicProvider:
    def complete(self, *, user, **_):
        text = json.loads(user)["requirements"]
        if text == PROMPTS["checkout"]:
            raw = {"type": "var", "name": "subtotal"}
            response = draft(text, variable="subtotal", output="free_delivery", decl={"kind": "int", "unit": "USD_cent"},
                             upper=12740, cutoff=4375, category="boundary_inclusion",
                             readings={"strict": ("gt", raw), "inclusive": ("gte", raw)})
        elif text == PROMPTS["grade"]:
            raw = {"type": "var", "name": "grade"}
            response = draft(text, variable="grade", output="passed", decl={"kind": "decimal", "unit": "grade", "scale": 2},
                             upper=1200, cutoff=840, category="rounding_position",
                             readings={"raw": ("gte", raw), "rounded": ("gte", {"type": "ref", "id": "shown"})},
                             definitions=({"id": "shown", "expr": {"type": "round", "arg": raw, "step": 10, "mode": "HALF_UP"}},))
        elif text == SINGLE:
            response = single(text)
        else:
            if text == OUTAGE:
                raise AnalysisFailure("dependency_failure", "Deterministic provider outage.", dependency="extraction")
            response = {"status": "missing_facts" if text == MISSING else "unsupported_specification",
                        "specification": None, "provenance": None,
                        "missing_facts": ["What is the checkout cutoff?"] if text == MISSING else []}
        return json.dumps(response)


def create_workflow_app():
    app = create_app()
    production = app.state.adapters
    app.state.adapters = replace(production, mode="fixture", extractor=LiveExtractor(DeterministicProvider(), production.semantic_validator))
    return app
