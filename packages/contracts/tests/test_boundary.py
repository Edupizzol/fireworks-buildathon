from __future__ import annotations

import copy
import json
from typing import Any

from counterspec_contracts import validate_spec
from conftest import VALID_DIR

EDU = json.loads((VALID_DIR / "education_grade_rounding.json").read_text(encoding="utf-8"))


def test_cs01_enforces_structure_while_cs04_owns_type_inference() -> None:
    """Document the CS-01 / CS-04 boundary with a deliberately ill-typed AST.

    CS-01 owns JSON shape, strict scalar types, local node invariants,
    reference integrity, evidence spans, and resource limits. Static type
    compatibility (for example, ``ite`` arm compatibility and observable
    output schema compatibility) belongs to CS-04 and is intentionally not
    duplicated here.
    """

    payload: dict[str, Any] = copy.deepcopy(EDU)
    # The branch arms are structurally valid nodes but have different types:
    # ``shown`` is decimal and ``cutoff`` is decimal, so replace one arm with
    # a boolean constant to create a semantic type error.
    payload["definitions"][0]["expr"] = {
        "type": "ite",
        "condition": {"type": "var", "name": "grade"},
        "then_expr": {"type": "const", "kind": "bool", "value": True},
        "else_expr": {"type": "const", "kind": "decimal", "unit": "grade", "scale": 2, "value": 700},
    }
    # CS-01 accepts this structurally; CS-04 must reject it during static type
    # checking. The condition is also a decimal, another CS-04 type error.
    spec = validate_spec(json.dumps(payload))
    assert spec.definitions[0].id == "shown"
