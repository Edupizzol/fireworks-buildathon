from dataclasses import replace
from itertools import combinations
from random import Random

import pytest

from counterspec_backend.solver import (
    EvidenceConsistencyError,
    RelationshipKind as Kind,
    Status,
    compare_pair,
    compare_pairs,
    group_equivalent,
)
from counterspec_backend.solver._equivalence import _UnionFind
from counterspec_contracts import MAX_INTERPRETATIONS, validate_spec

from test_pairs import CHECKOUT, EDUCATION, EMPLOYMENT, load


def _constant(value):
    return {"type": "const", "kind": "int", "unit": "item", "value": value}


def _synthetic(offsets):
    x = {"type": "var", "name": "x"}
    return validate_spec({
        "csl_version": "csl/1", "source": "Synthetic arithmetic rules",
        "inputs": {"x": {"kind": "int", "unit": "item"}}, "domains": {"x": {"min": -3, "max": 3}},
        "outputs": {"y": {"kind": "int", "unit": "item"}}, "observables": ["y"],
        "source_evidence": [], "assumptions": [], "definitions": [], "ambiguities": [],
        "interpretations": [
            {"id": chr(65 + i), "decisions": {}, "results": {"y": {
                "type": "add" if i % 2 == 0 else "sub", "left": x,
                "right": _constant(offset if i % 2 == 0 else -offset),
            }}} for i, offset in enumerate(offsets)
        ],
    })


def _classes(result):
    return tuple(tuple(member.id for member in group.members) for group in result.classes)


def _relationships(result):
    return {r.interpretation_ids: r for r in result.relationships}


def _graph_components(spec, evidence):
    neighbors = {i.id: set() for i in spec.interpretations}
    for proof in evidence:
        if proof.status is Status.EQUIVALENT_WITHIN_DOMAIN:
            a, b = proof.interpretation_ids
            neighbors[a].add(b)
            neighbors[b].add(a)
    components = []
    visited = set()
    for start in sorted(neighbors):
        if start in visited:
            continue
        stack = [start]
        component = set()
        while stack:
            item = stack.pop()
            if item in component:
                continue
            component.add(item)
            stack.extend(neighbors[item] - component)
        components.append(tuple(sorted(component)))
        visited.update(component)
    return tuple(components)


def test_union_find_size_and_compression():
    uf = _UnionFind("ABCDE")
    uf.union("A", "B")
    uf.union("C", "D")
    uf.union("A", "C")
    assert uf.parent["D"] == "C"
    uf.union("E", "A")  # smaller first argument must join the larger tree
    assert uf.parent["E"] == "A"
    assert uf.find("D") == "A"
    assert uf.parent["D"] == "A"
    uf.union("D", "B")
    assert uf.size["A"] == 5


@pytest.mark.parametrize("offsets,expected", [
    ([0], (("A",),)),
    ([0, 1, 2], (("A",), ("B",), ("C",))),
    ([0, 0, 0], (("A", "B", "C"),)),
    ([0, 1, 1, 0, 2], (("A", "D"), ("B", "C"), ("E",))),
])
def test_synthetic_with_existing_solver_evidence(offsets, expected):
    spec = _synthetic(offsets)
    evidence = compare_pairs(spec)
    result = group_equivalent(spec, evidence)
    assert _classes(result) == _graph_components(spec, evidence) == expected
    assert not result.unresolved_pairs
    assert tuple((r.interpretation_ids, r.kind) for r in result.relationships) == tuple(
        ((a, b), Kind.DIRECT_EQUIVALENCE if offsets[ord(a) - 65] == offsets[ord(b) - 65]
         else Kind.VERIFIED_DIVERGENCE) for a, b in combinations((i.id for i in spec.interpretations), 2)
    )
    for group, members in zip(result.classes, expected, strict=True):
        assert group.class_id == group.representative_id == members[0]


def test_transitive_chain_retains_unknown_and_missing_distinctions(monkeypatch):
    spec = _synthetic([0, 0, 0, 0])
    ab, bc, cd = (compare_pair(spec, *pair) for pair in ("AB", "BC", "CD"))
    unknown = {r.interpretation_ids: r for r in compare_pairs(spec, max_pairs=0)}
    ac = unknown["A", "C"]

    def no_queries(*args, **kwargs):
        pytest.fail("grouping must not invoke Z3")

    monkeypatch.setattr("counterspec_backend.solver._compare._Budget.check", no_queries)
    partial = group_equivalent(spec, [ab, bc, ac, unknown["A", "D"]])
    assert _classes(partial) == (("A", "B", "C"), ("D",))
    assert partial.unresolved_pairs == (("A", "D"), ("B", "D"), ("C", "D"))
    relationships = _relationships(partial)
    assert relationships["A", "C"].kind is Kind.TRANSITIVE_EQUIVALENCE
    assert relationships["A", "C"].comparisons == (ac,)
    assert relationships["A", "D"].comparisons == (unknown["A", "D"],)
    assert relationships["B", "D"].comparisons == ()

    full = group_equivalent(spec, [ab, bc, cd, ac])
    assert _classes(full) == (("A", "B", "C", "D"),)
    assert full.unresolved_pairs == ()
    assert _relationships(full)["A", "D"].kind is Kind.TRANSITIVE_EQUIVALENCE
    assert _relationships(full)["A", "D"].comparisons == ()


@pytest.mark.parametrize("status", [Status.UNKNOWN, Status.EMPTY_DOMAIN, Status.UNSUPPORTED,
                                    Status.UNSAFE_EVALUATION, Status.REPLAY_FAILURE])
def test_nonproof_statuses_do_not_merge(status):
    spec = _synthetic([0, 0])
    unknown, = compare_pairs(spec, max_pairs=0)
    result = group_equivalent(spec, [replace(unknown, status=status, reason=status.value)])
    assert _classes(result) == (("A",), ("B",))
    assert result.unresolved_pairs == (("A", "B"),)
    assert result.relationships[0].comparisons[0].reason == status.value


def test_contradictory_verified_divergence_direct_and_transitive():
    spec = _synthetic([0, 0, 1])
    ab, ac, bc = compare_pairs(spec)
    assert ac.status is bc.status is Status.DIVERGENT
    # Emulate inconsistent CS-05 proof evidence in the same scope; retain a real replayed witness.
    forged_bc = replace(ab, interpretation_ids=("B", "C"))
    forged_ac = replace(ab, interpretation_ids=("C", "A"))
    for evidence in ([ac, forged_ac], [ac, ab, forged_bc], [forged_bc, ab, ac]):
        with pytest.raises(EvidenceConsistencyError, match="verified divergence") as error:
            group_equivalent(spec, evidence)
        assert error.value.interpretation_ids == ("A", "C")


@pytest.mark.parametrize("status,message", [
    (Status.EMPTY_DOMAIN, "empty-domain"), (Status.UNSAFE_EVALUATION, "domain-wide safety"),
])
def test_contradictory_domain_or_safety(status, message):
    spec = _synthetic([0, 0])
    proof, = compare_pairs(spec)
    with pytest.raises(EvidenceConsistencyError, match=message):
        group_equivalent(spec, [proof, replace(proof, status=status, reason=message)])


def test_no_divergence_inferred_for_unchecked_pair():
    spec = _synthetic([0, 0, 1])
    result = group_equivalent(spec, [compare_pair(spec, "A", "B"), compare_pair(spec, "A", "C")])
    assert _relationships(result)["A", "C"].kind is Kind.VERIFIED_DIVERGENCE
    assert result.unresolved_pairs == (("B", "C"),)


def test_duplicate_and_reversed_evidence_is_retained():
    spec = _synthetic([0, 0, 1])
    ab, ca, ba = (compare_pair(spec, *pair) for pair in ("AB", "CA", "BA"))
    evidence = [ca, ba, ab, ab]
    result = group_equivalent(spec, evidence)
    assert result == group_equivalent(spec, reversed(evidence))
    pairs = _relationships(result)
    assert pairs["A", "B"].comparisons == (ab, ab, ba)
    assert pairs["A", "C"].comparisons[0] is ca
    assert tuple(run.interpretation_id for run in ca.counterexample.evaluations) == ("C", "A")


def test_maximum_candidates_shuffled_and_checked_against_graph():
    spec = _synthetic([i // 4 for i in range(MAX_INTERPRETATIONS)])
    evidence = compare_pairs(spec)
    assert len(evidence) == MAX_INTERPRETATIONS * (MAX_INTERPRETATIONS - 1) // 2
    rng = Random(29)
    data = spec.model_dump(mode="json")
    rng.shuffle(data["interpretations"])
    shuffled_spec = validate_spec(data)
    for subset in [list(evidence), *[rng.sample(evidence, i) for i in range(len(evidence))]]:
        reference = group_equivalent(spec, subset)
        rng.shuffle(subset)
        result = group_equivalent(shuffled_spec, subset)
        assert _classes(result) == _graph_components(spec, subset) == _classes(reference)
        assert (result.scope_id, result.classes, result.relationships) == (
            reference.scope_id, reference.classes, reference.relationships,
        )


@pytest.mark.parametrize("name,only_display,classes,kind", [
    (EDUCATION, False, (("A",), ("B",)), Kind.VERIFIED_DIVERGENCE),
    (EDUCATION, True, (("A", "B"),), Kind.DIRECT_EQUIVALENCE),
    (CHECKOUT, False, (("additive_after",), ("additive_before",), ("sequential_after",), ("sequential_before",)),
     Kind.VERIFIED_DIVERGENCE),
    (EMPLOYMENT, False, (("base_basis",), ("overtime_basis",)), Kind.VERIFIED_DIVERGENCE),
])
def test_reference_fixture_partitions(name, only_display, classes, kind):
    data = load(name)
    if only_display:
        data["observables"] = ["displayed"]
    spec = validate_spec(data)
    evidence = compare_pairs(spec)
    result = group_equivalent(spec, evidence)
    assert _classes(result) == classes
    assert {r.kind for r in result.relationships} == {kind}
    assert result.unresolved_pairs == ()
    assert result.specification is spec
    originals = {i.id: i for i in spec.interpretations}
    assert all(i is originals[i.id] for cls in result.classes for i in cls.members)
    if len(data["observables"]) > 1:
        reordered = validate_spec(dict(data, observables=list(reversed(data["observables"]))))
        assert group_equivalent(reordered, evidence).relationships == result.relationships


def test_reject_foreign_or_unbound_evidence():
    data = load(EDUCATION)
    spec = validate_spec(dict(data, observables=["displayed"]))
    proof = compare_pair(spec, "A", "B")
    assert proof.status is Status.EQUIVALENT_WITHIN_DOMAIN
    changed_bounds = validate_spec(dict(data, observables=["displayed"], domains={"grade": {"min": 0, "max": 999}}))
    changed_ast = spec.model_dump(mode="json")
    changed_ast["interpretations"][0]["results"]["displayed"] = {"type": "var", "name": "grade"}
    for foreign in (validate_spec(data), changed_bounds, validate_spec(changed_ast)):
        with pytest.raises(ValueError, match="proof scope"):
            group_equivalent(foreign, [proof])
    for invalid in (replace(proof, scope_id=None), replace(proof, scope_id="old-proof-semantics"),
                    replace(proof, domains=changed_bounds.domains), replace(proof, observables=("passed",))):
        with pytest.raises(ValueError, match="proof scope"):
            group_equivalent(spec, [invalid])
    for ids in (("A", "A"), ("A", "foreign")):
        with pytest.raises(ValueError, match="distinct declared"):
            group_equivalent(spec, [replace(proof, interpretation_ids=ids)])
