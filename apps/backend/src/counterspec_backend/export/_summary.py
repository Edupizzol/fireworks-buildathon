"""Render selected rules as plain text, never as executable code."""

from counterspec_contracts import MAX_TEXT_LENGTH, Specification, format_decimal
from counterspec_contracts.ast import Expr

_BINARY = {
    "add": "{left} plus {right}", "sub": "{left} minus {right}",
    "min": "the smaller of {left} and {right}", "max": "the larger of {left} and {right}",
    "and": "{left} and {right}", "or": "{left} or {right}",
    "implies": "{left} implies {right}", "xor": "exactly one of {left} and {right}",
    "eq": "{left} equals {right}", "neq": "{left} does not equal {right}",
    "lt": "{left} is less than {right}", "lte": "{left} is at most {right}",
    "gt": "{left} exceeds {right}", "gte": "{left} is at least {right}",
}
_UNARY = {
    "neg": "the negative of {arg}", "abs": "the absolute value of {arg}", "not": "not {arg}",
    "mul_const": "{arg} multiplied by {factor}",
    "div_const": "{arg} divided by {divisor}, rounded to scale {target_scale} using {mode}",
    "round": "{arg} rounded to a multiple of {step} ticks using {mode}",
    "floor": "{arg} rounded down to a multiple of {step} ticks",
    "ceil": "{arg} rounded up to a multiple of {step} ticks",
}


def summarize(spec: Specification) -> str:
    selected, = spec.interpretations
    definitions = {item.id: item.expr for item in spec.definitions}
    referenced = {}

    def phrase(node: Expr) -> str:
        match node.type:
            case "const":
                if node.kind == "bool":
                    return "true" if node.value else "false"
                number = format_decimal(node.value, node.scale) if node.scale else str(node.value)
                return f"{number} {node.unit}"
            case "var":
                return f"input `{node.name}`"
            case "ref":
                if node.id not in referenced:
                    referenced[node.id] = phrase(definitions[node.id])
                return f"rule `{node.id}`"
            case "ite":
                return f"(if {phrase(node.condition)}, then {phrase(node.then_expr)}, otherwise {phrase(node.else_expr)})"
            case op if op in _BINARY:
                return "(" + _BINARY[op].format(left=phrase(node.left), right=phrase(node.right)) + ")"
            case op:
                fields = {key: getattr(node, key, None) for key in ("factor", "divisor", "target_scale", "step", "mode")}
                return "(" + _UNARY[op].format(arg=phrase(node.arg), **fields) + ")"

    lines = [f"Confirmed behavior: {selected.id}. See specification.json for the complete rules and source."]
    for ambiguity, option in sorted(selected.decisions.items()):
        topic = ambiguity.replace("_", " ").replace("-", " ")
        choice = option.replace("_", " ").replace("-", " ")
        lines.append(f"For {topic}, use {choice}.")
    lines.append("")
    lines.extend(f"Return `{name}` as {phrase(expr)}." for name, expr in sorted(selected.results.items()))
    lines.extend(f"Rule `{name}` means {text}." for name, text in referenced.items())
    lines.extend(("", "Original requirement (for context):", spec.source, "", "Recorded assumptions:"))
    lines.extend(f"- {item.text}" for item in spec.assumptions)
    summary = "\n".join(lines)
    return summary if len(summary) <= MAX_TEXT_LENGTH else summary[:MAX_TEXT_LENGTH - 1] + "…"
