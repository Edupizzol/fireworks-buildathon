import asyncio
from dataclasses import replace

import httpx

from counterspec_backend.analysis.adapters import AnalysisFailure
from counterspec_backend.api.analysis import get_adapters
from counterspec_backend.api.main import create_app

from analysis_fixtures import fixture_adapters


class RecordingExtractor:
    def __init__(self):
        self.languages = []

    def extract(self, text, *, deadline, language="en"):
        self.languages.append(language)
        raise AnalysisFailure("missing_facts", "Need a fact", missing_facts=("Qual é o limite?",))


def test_analyze_forwards_opt_in_language_to_extractor():
    extractor = RecordingExtractor()
    app = create_app()
    app.dependency_overrides[get_adapters] = lambda: replace(fixture_adapters(), extractor=extractor)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            pt = await client.post("/analyze", json={"text": "Uma regra em português.", "language": "pt-BR"})
            default = await client.post("/analyze", json={"text": "An English rule."})
            return pt, default

    pt, default = asyncio.run(run())
    assert pt.status_code == 422 and pt.json()["error"] == "missing_facts"
    assert default.status_code == 422 and default.json()["error"] == "missing_facts"
    assert extractor.languages == ["pt-BR", "en"]
