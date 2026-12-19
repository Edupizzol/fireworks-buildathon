"""Opt-in test/demo wiring only. The default application never imports this module."""

from pathlib import Path

from counterspec_contracts import validate_spec

from counterspec_backend.analysis.adapters import Adapters, AnalysisFailure, Extraction, ValidatedSpecification
from counterspec_backend.api.analysis import get_adapters
from counterspec_backend.api.main import create_app

FIXTURES = Path(__file__).resolve().parents[4] / "tests/fixtures/csl/valid"
DOMAINS = ("education_grade_rounding", "checkout_discount_shipping", "employment_overtime_weekend")
DOCUMENTS = {name: validate_spec((FIXTURES / f"{name}.json").read_bytes()) for name in DOMAINS}
EDUCATION = DOCUMENTS[DOMAINS[0]]
DISPLAYED = validate_spec({**EDUCATION.model_dump(mode="json"), "observables": ["displayed"]})
EXPLICIT = validate_spec({**EDUCATION.model_dump(mode="json"), "interpretations": [EDUCATION.interpretations[0].model_dump(mode="json")]})


class FixtureExtractor:
    def extract(self, text, *, deadline, language="en"):
        deadline.require_time()
        for spec in DOCUMENTS.values():
            if text == spec.source:
                return Extraction(spec.to_json())
        raise AnalysisFailure("unsupported_specification", "Fixture mode accepts only exact committed requirement text")


class FixtureValidator:
    trusted = frozenset(spec.to_json(indent=None) for spec in (*DOCUMENTS.values(), DISPLAYED, EXPLICIT))

    def validate(self, specification, *, provenance, deadline):
        deadline.require_time()
        if provenance is not None or specification.to_json(indent=None) not in self.trusted:
            raise AnalysisFailure("unsupported_specification", "Fixture mode accepts only allowlisted documents")
        return ValidatedSpecification(specification, ("Trusted fixture allowlist; no live semantic validation or extraction.",))


def fixture_adapters():
    return Adapters(mode="fixture", extractor=FixtureExtractor(), semantic_validator=FixtureValidator())


def create_fixture_app():
    app = create_app()
    app.dependency_overrides[get_adapters] = fixture_adapters
    return app
