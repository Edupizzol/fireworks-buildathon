"""Strict JSON decoding shared by CSL document entry points."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from .errors import ContractValidationError, ErrorCode, issue_from_pydantic, make_issue
from .limits import MAX_JSON_DEPTH, MAX_SAFE_INT

_MAX_INTEGER_DIGITS = len(str(MAX_SAFE_INT))


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContractValidationError([
                make_issue(ErrorCode.DUPLICATE_JSON_KEY, "$", f"duplicate JSON object key: {key!r}", key=key)
            ])
        result[key] = value
    return result


def _reject_float(token: str) -> Any:
    raise ContractValidationError([
        make_issue(ErrorCode.BINARY_FLOAT_LITERAL, "$", "floating-point or non-finite JSON literal", literal=token)
    ])


def _parse_integer(token: str) -> int:
    digits = len(token) - token.startswith("-")
    if digits > _MAX_INTEGER_DIGITS:
        raise ContractValidationError([
            make_issue(ErrorCode.OUT_OF_SAFE_INTEGER_RANGE, "$", "integer literal exceeds the JSON safe range", digits=digits)
        ])
    # Keep short tokens as integers so field validation can report a precise path.
    return int(token)


def _check_nesting(text: str) -> None:
    """Bound nesting before the recursive decoder; leave syntax checks to it."""
    depth = 0
    in_string = escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ContractValidationError([
                    make_issue(ErrorCode.RESOURCE_LIMIT, "$", "JSON nesting limit exceeded", limit=MAX_JSON_DEPTH, offset=index)
                ])
        elif char in "]}":
            depth -= 1
            if depth < 0:
                # The decoder will reject the unmatched close, before any later nesting.
                return


def strict_json_loads(text: str | bytes | bytearray) -> Any:
    """Decode bounded UTF-8 JSON and raise structured errors for rejected text."""
    if not isinstance(text, str):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ContractValidationError([
                make_issue(ErrorCode.INVALID_JSON, "$", "JSON input must be UTF-8", byte_offset=exc.start)
            ]) from exc
    _check_nesting(text)
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_int=_parse_integer,
            parse_float=_reject_float,
            parse_constant=_reject_float,
        )
    except json.JSONDecodeError as exc:
        raise ContractValidationError([
            make_issue(ErrorCode.INVALID_JSON, "$", f"invalid JSON: {exc.msg}", line=exc.lineno, column=exc.colno)
        ]) from exc


_ModelT = TypeVar("_ModelT", bound=BaseModel)


def validate_document(model: type[_ModelT], data: str | bytes | bytearray | Mapping[str, Any]) -> _ModelT:
    raw = strict_json_loads(data) if isinstance(data, (str, bytes, bytearray)) else data
    if not isinstance(raw, Mapping):
        raise ContractValidationError([make_issue(ErrorCode.INVALID_CONTRACT, "$", "CSL payload must be a JSON object")])
    try:
        return model.model_validate(raw if isinstance(raw, dict) else dict(raw))
    except ValidationError as exc:
        raise ContractValidationError([issue_from_pydantic(error) for error in exc.errors()]) from exc
