"""Deterministic JSON Schema generation for the CSL v1 contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .specification import ProvenanceSidecar, Specification

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SPEC_SCHEMA_ID = "https://counterspec.dev/schemas/csl-v1.schema.json"
PROVENANCE_SCHEMA_ID = "https://counterspec.dev/schemas/csl-v1-provenance.schema.json"


def generate_specification_schema() -> dict[str, Any]:
    schema = Specification.model_json_schema(mode="validation")
    schema["$schema"] = SCHEMA_DIALECT
    schema["$id"] = SPEC_SCHEMA_ID
    schema["title"] = "CounterSpec Language v1 Specification"
    schema["description"] = (
        "Closed, versioned CSL v1 envelope. Structural shape is described here; "
        "cross-field invariants are enforced by counterspec_contracts.validate_spec."
    )
    return schema


def generate_provenance_schema() -> dict[str, Any]:
    schema = ProvenanceSidecar.model_json_schema(mode="validation")
    schema["$schema"] = SCHEMA_DIALECT
    schema["$id"] = PROVENANCE_SCHEMA_ID
    schema["title"] = "CounterSpec Language v1 Provenance Sidecar"
    schema["description"] = "Optional public-safe provenance sidecar for live extraction."
    return schema


def render_schema(schema: dict[str, Any]) -> str:
    """Render a schema with stable key order and trailing newline."""

    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_schemas(output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    spec_path = output_dir / "csl-v1.schema.json"
    provenance_path = output_dir / "csl-v1-provenance.schema.json"
    spec_path.write_text(render_schema(generate_specification_schema()), encoding="utf-8")
    provenance_path.write_text(render_schema(generate_provenance_schema()), encoding="utf-8")
    return spec_path, provenance_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate CSL v1 JSON Schemas")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "schemas",
        help="Directory for generated schemas",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if generated schemas differ from files already on disk",
    )
    args = parser.parse_args(argv)

    spec_schema = render_schema(generate_specification_schema())
    provenance_schema = render_schema(generate_provenance_schema())
    spec_path = args.output_dir / "csl-v1.schema.json"
    provenance_path = args.output_dir / "csl-v1-provenance.schema.json"

    if args.check:
        mismatches = []
        for path, expected in ((spec_path, spec_schema), (provenance_path, provenance_schema)):
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                mismatches.append(str(path))
        if mismatches:
            print("Schema drift detected: " + ", ".join(mismatches))
            return 1
        print("CSL v1 schemas are up to date.")
        return 0

    args.output_dir.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(spec_schema, encoding="utf-8")
    provenance_path.write_text(provenance_schema, encoding="utf-8")
    print(f"Wrote {spec_path} and {provenance_path}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
