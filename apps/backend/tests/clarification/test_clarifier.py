from dataclasses import replace
from pathlib import Path

import pytest
from counterspec_contracts import validate_spec

from counterspec_backend import solver
from counterspec_backend.analysis.adapters import AnalysisFailure, Answer, Deadline
from counterspec_backend.clarification import InformationGainClarifier


@pytest.fixture(scope="module")
def checkout():
    path = Path(__file__).resolve().parents[4] / "tests/fixtures/csl/valid/checkout_discount_shipping.json"
    return validate_spec(path.read_bytes())


def clarify(evidence, *answers):
    return InformationGainClarifier().clarify(evidence, answers, deadline=Deadline.start(2000))


def rank_fixture(checkout):
    # Class sizes by option: shipping 1:3, stacking 2:2. Duplicating the first
    # class twice flips the ranking if each syntactic candidate gets a vote.
    data = checkout.model_dump(mode="json")
    candidates = data["interpretations"]
    for index, candidate in enumerate(candidates):
        candidate["results"]["total"] = {"type": "const", "kind": "int", "unit": "USD_cent", "value": index}
        candidate["decisions"]["shipping_timing"] = "before_discounts" if index == 0 else "after_discounts"
    candidates.extend({**candidates[0], "id": f"duplicate_{index}"} for index in range(2))
    return data


def test_information_gain_uses_uniform_priors_over_proven_classes(checkout):
    spec = validate_spec(rank_fixture(checkout))
    pairs = solver.compare_pairs(spec)
    partition = solver.group_equivalent(spec, pairs)
    assert sorted(len(group.members) for group in partition.classes) == [1, 1, 1, 3]
    assert clarify(partition).question.ambiguity_id == "stacking"
    # With the equivalence proofs withheld, ranking is provisional and the
    # three unmerged components have separate weights, not proven differences.
    partial = solver.group_equivalent(spec, (p for p in pairs if p.status is solver.Status.DIVERGENT))
    question = clarify(partial)
    assert question.question.ambiguity_id == "shipping_timing"
    assert "provisional" in question.limitations[0]


def test_equivalence_class_spanning_options_is_not_assigned_by_representative(checkout):
    data = rank_fixture(checkout)
    for candidate in data["interpretations"]:
        candidate["results"]["total"]["value"] %= 2
    spec = validate_spec(data)
    partition = solver.group_equivalent(spec, solver.compare_pairs(spec))
    # Both classes support both stacking options. Only shipping provides info.
    first = clarify(partition)
    assert first.question.ambiguity_id == "shipping_timing"
    after = clarify(partition, Answer(ambiguity_id="shipping_timing", option_id="after_discounts"))
    assert set(after.viable_ids) == {"additive_after", "sequential_before", "sequential_after"}
    assert after.question.ambiguity_id == "stacking"


def test_ties_and_witness_selection_are_deterministic(checkout):
    pairs = solver.compare_pairs(checkout)
    expected = clarify(solver.group_equivalent(checkout, pairs))
    assert expected.question.ambiguity_id == "shipping_timing"
    assert expected.question.witness_pair is not None
    for results in (pairs, reversed(pairs), pairs[2:] + pairs[:2]):
        assert clarify(solver.group_equivalent(checkout, results)) == expected


def test_inconclusive_comparisons_do_not_eliminate_candidates(checkout):
    pairs = solver.compare_pairs(checkout)
    unknown = tuple(replace(p, status=solver.Status.UNKNOWN, reason="solver unknown", counterexample=None) for p in pairs)
    incomplete = solver.group_equivalent(checkout, unknown)
    state = clarify(incomplete)
    assert state.status == "INCONCLUSIVE"
    assert set(state.viable_ids) == {item.id for item in checkout.interpretations}
    assert not state.history and state.question is None
    assert any("unresolved" in note for note in state.limitations)

    mixed = solver.group_equivalent(checkout, (pairs[0], *unknown[1:]))
    assert clarify(mixed).status == "QUESTION"
    assert clarify(mixed).viable_ids == state.viable_ids
    assert "unresolved" in clarify(mixed).limitations[0]
    # Previously accepted answers replay even if the proof budget changed.
    answer = Answer(ambiguity_id="shipping_timing", option_id="after_discounts")
    replayed = clarify(incomplete, answer)
    assert replayed.viable_ids == ("additive_after", "sequential_after")
    assert replayed.status == "INCONCLUSIVE"
    assert replayed.history == clarify(mixed, answer).history


def test_verified_difference_without_a_decision_branch_is_inconclusive(checkout):
    data = checkout.model_dump(mode="json")
    data["ambiguities"] = []
    for item in data["interpretations"]:
        item["decisions"] = {}
    spec = validate_spec(data)
    state = clarify(solver.group_equivalent(spec, solver.compare_pairs(spec)))
    assert state.status == "INCONCLUSIVE"
    assert len(state.viable_ids) == 4 and "No declared ambiguity" in state.limitations[-1]


def test_replay_rejects_invalid_and_repeated_branches(checkout):
    partition = solver.group_equivalent(checkout)
    answer = Answer(ambiguity_id="shipping_timing", option_id="after_discounts")
    for answers in ((answer, answer), (Answer(ambiguity_id="shipping_timing", option_id="invented"),)):
        with pytest.raises(AnalysisFailure) as caught:
            clarify(partition, *answers)
        assert caught.value.code == "invalid_request"


def test_inherited_divergence_does_not_attach_a_nonviable_witness(checkout):
    data = rank_fixture(checkout)
    data["interpretations"] = data["interpretations"][:4]
    for original, candidate in zip(checkout.interpretations, data["interpretations"], strict=True):
        candidate["decisions"] = dict(original.decisions)
        candidate["results"]["total"]["value"] = int(original.decisions["stacking"] == "sequential")
    spec = validate_spec(data)
    pairs = tuple(solver.compare_pair(spec, *ids) for ids in (
        ("additive_before", "additive_after"), ("sequential_before", "sequential_after"),
        ("additive_before", "sequential_before"),
    ))
    partition = solver.group_equivalent(spec, pairs)
    state = clarify(partition, Answer(ambiguity_id="shipping_timing", option_id="after_discounts"))
    assert state.viable_ids == ("additive_after", "sequential_after")
    assert state.question.ambiguity_id == "stacking"
    assert state.question.witness_pair is None
