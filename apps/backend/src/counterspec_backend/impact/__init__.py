"""Synthetic impact sampling over a validated CSL v1 specification (CS-15)."""

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from random import Random
from typing import Literal

from counterspec_contracts import Specification

from .. import engine

DEFAULT_SEED = 42
MAX_SEED = 2**32 - 1
MAX_SAMPLES = 1_000
MAX_EXAMPLES = 5


@dataclass(frozen=True, slots=True)
class NumericSummary:
    kind: Literal["int", "decimal"]
    unit: str
    disagreements: int
    signed_total: str
    signed_mean: str
    largest_absolute_deviation: str


@dataclass(frozen=True, slots=True)
class BooleanSummary:
    kind: Literal["bool"]
    disagreements: int
    false_to_true: int
    true_to_false: int


@dataclass(frozen=True, slots=True)
class Example:
    sample: int
    inputs: dict[str, int | bool]
    outputs: tuple[dict[str, engine.Value], dict[str, engine.Value]]
    differing_observables: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Simulation:
    interpretation_ids: tuple[str, str]
    seed: int
    distribution: Literal["independent_uniform_with_replacement_v1"]
    sample_count: int
    disagreement_count: int
    disagreement_frequency: str
    observables: dict[str, NumericSummary | BooleanSummary]
    examples: tuple[Example, ...]


def _scaled(ticks: int, scale: int) -> str:
    # Aggregate values may exceed the JSON safe integer range, unlike CSL outputs.
    if not scale:
        return str(ticks)
    sign = "-" if ticks < 0 else ""
    whole, fraction = divmod(abs(ticks), 10**scale)
    return f"{sign}{whole}.{fraction:0{scale}d}"


def simulate(
    spec: Specification, ids: tuple[str, str], *, seed: int = DEFAULT_SEED,
    sample_count: int = MAX_SAMPLES, check_budget: Callable[[], object] | None = None,
) -> Simulation:
    """Use CS-03 for both policies on each draw; never skip a failed evaluation.

    The caller supplies a structurally and semantically validated specification.
    """
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError(f"seed must be an integer in 0..{MAX_SEED}")
    if type(sample_count) is not int or not 1 <= sample_count <= MAX_SAMPLES:
        raise ValueError(f"sample_count must be an integer in 1..{MAX_SAMPLES}")

    rng = Random(seed)
    bounds: list[tuple[str, tuple[int, int] | None]] = []
    for name, decl in sorted(spec.inputs.items()):
        domain = spec.domains[name]
        if decl.kind == "bool":
            bounds.append((name, None))
        else:
            assert domain.min is not None and domain.max is not None  # CS-01
            bounds.append((name, (domain.min, domain.max)))
    names = spec.observables
    disagreements = dict.fromkeys(names, 0)
    increases = dict.fromkeys(names, 0)
    totals = dict.fromkeys(names, 0)
    largest = dict.fromkeys(names, 0)
    examples: list[Example] = []
    changed_rows = 0
    for index in range(1, sample_count + 1):
        if check_budget is not None:
            check_budget()
        inputs = {name: bool(rng.getrandbits(1)) if limits is None else rng.randint(*limits)
                  for name, limits in bounds}
        left = engine.evaluate(spec, ids[0], inputs).outputs
        right = engine.evaluate(spec, ids[1], inputs).outputs
        changed = tuple(name for name in names if left[name].value != right[name].value)
        if not changed:
            continue
        changed_rows += 1
        for name in changed:
            disagreements[name] += 1
            if spec.outputs[name].kind == "bool":
                increases[name] += int(right[name].value)
            else:
                delta = int(right[name].value) - int(left[name].value)
                totals[name] += delta
                largest[name] = max(largest[name], abs(delta))
        if len(examples) < MAX_EXAMPLES and all(example.inputs != inputs for example in examples):
            examples.append(Example(index, inputs, ({name: left[name] for name in names},
                                                    {name: right[name] for name in names}), changed))

    summaries: dict[str, NumericSummary | BooleanSummary] = {}
    for name in names:
        decl = spec.outputs[name]
        count = disagreements[name]
        if decl.kind == "bool":
            summaries[name] = BooleanSummary("bool", count, increases[name], count - increases[name])
        else:
            scale = decl.scale or 0
            assert decl.unit is not None
            summaries[name] = NumericSummary(
                decl.kind, decl.unit, count, _scaled(totals[name], scale),
                str(Fraction(totals[name], sample_count * 10**scale)), _scaled(largest[name], scale),
            )
    if check_budget is not None:
        check_budget()
    return Simulation(ids, seed, "independent_uniform_with_replacement_v1", sample_count, changed_rows,
                      str(Fraction(changed_rows, sample_count)), summaries, tuple(examples))
