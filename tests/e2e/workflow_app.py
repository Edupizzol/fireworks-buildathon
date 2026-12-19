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
