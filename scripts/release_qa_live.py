"""Opt-in CS-23 unseen-domain live check; prints sanitized results only."""

from __future__ import annotations

import asyncio
import os
import sys

import httpx
from counterspec_contracts import validate_provenance_sidecar, validate_spec

from counterspec_backend.api.main import create_app
from counterspec_backend.engine import evaluate

PROMPT = (
    "An inventory `stock` is an integer number of units from 0 to 500 units inclusive. "
    "Return the Boolean `reorder` when stock is strictly below 25 units."
)


async def main() -> int:
    for key in ("COUNTERSPEC_INFERENCE_API_KEY", "COUNTERSPEC_INFERENCE_MODEL"):
        if not os.environ.get(key, "").strip():
            print(f"inventory: missing {key}", file=sys.stderr)
            return 2

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()),
        base_url="http://test",
    ) as client:
        response = await client.post("/analyze", json={"text": PROMPT})

    if response.status_code != 200:
        category = "unknown"
        if response.headers.get("content-type", "").startswith("application/json"):
            category = response.json().get("error", "unknown")
        print(f"inventory: HTTP {response.status_code}, category {category}")
        return 1

    data = response.json()
    if data.get("mode") != "live":
        print("inventory: expected live mode")
        return 1
    spec = validate_spec(data["specification"])
    if spec.source != PROMPT or not spec.source_evidence:
        print("inventory: source grounding failed")
        return 1
    if data.get("provenance") is None:
        print("inventory: provenance missing")
        return 1
    validate_provenance_sidecar(data["provenance"], spec)
    if spec.ambiguities or len(spec.interpretations) != 1:
        print("inventory: expected one explicit interpretation")
        return 1

    name, = spec.inputs
    observable, = spec.observables
    actual = [
        evaluate(spec, spec.interpretations[0].id, {name: value}).outputs[observable].value
        for value in (24, 25)
    ]
    if actual != [True, False]:
        print(f"inventory: boundary outputs unexpected: {actual}")
        return 1

    print(
        f"inventory: live CSL v1 accepted; {len(spec.source_evidence)} grounded spans; "
        "boundary outputs verified"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
