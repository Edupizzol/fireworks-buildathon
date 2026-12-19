"""Rank grounded CSL questions and replay explicit decisions over scoped evidence."""

from collections import Counter
from collections.abc import Iterable
from math import fsum, log2

from counterspec_contracts import MAX_TEXT_LENGTH

from ..analysis.adapters import AnalysisFailure, Answer, Clarification, Deadline, Decision, Question
from ..solver import EquivalencePartition, RelationshipKind


def _entropy(probabilities: Iterable[float]) -> float:
    return -fsum(p * log2(p) for p in probabilities)


def _information_gain(supports: dict[str, frozenset[str]]) -> float:
    # P(class) is uniform; within a class use uniform mass over distinct options,
    # not over candidate IDs. This is a ranking model, not an inference of intent.
    mass: Counter[str] = Counter()
    for options in supports.values():
        for option in sorted(options):
            mass[option] += 1 / len(options)
    return _entropy(total / len(supports) for total in mass.values()) - (
        fsum(log2(len(options)) for options in supports.values()) / len(supports)
    )


class InformationGainClarifier:
    """CS-10 implementation of the stateless CS-09 Clarifier protocol."""

    def clarify(
        self, evidence: EquivalencePartition, answers: tuple[Answer, ...], *, deadline: Deadline,
    ) -> Clarification:
        deadline.require_time()
        spec = evidence.specification
        ambiguities = {item.id: item for item in spec.ambiguities}
        candidates = {item.id: item for item in spec.interpretations}
        viable = tuple(sorted(candidates))
        history = []
        answered = set()
        # Replay against declared branches, not today's (potentially different) solver ranking.
        for answer in answers:
            deadline.require_time()
            key = answer.ambiguity_id
            if key not in ambiguities or key in answered:
                raise AnalysisFailure("invalid_request", "Answer names an unknown or already answered ambiguity")
            remaining = tuple(item for item in viable if candidates[item].decisions[key] == answer.option_id)
            if not remaining or remaining == viable:
                raise AnalysisFailure("invalid_request", "Answer must select an available branch of a still-open ambiguity")
            eliminated = tuple(item for item in viable if item not in remaining)
            history.append(Decision(
                answer=answer, remaining_ids=remaining, eliminated_ids=eliminated,
                rationale=f"Kept only candidates declaring {answer.option_id} for {key}, as explicitly answered.",
            ))
            answered.add(key)
            viable = remaining

        class_of = {member.id: group.class_id for group in evidence.classes for member in group.members}
        live_classes = set(class_of[item] for item in viable)
        if len(live_classes) == 1:
            return Clarification(
                status="RESOLVED", viable_ids=viable, history=tuple(history),
                limitations=("One viable behavior within the declared bounds and observables; no candidate was automatically selected.",),
            )

        unresolved = any(left in viable and right in viable for left, right in evidence.unresolved_pairs)
        limitations = ("Some viable comparisons are unresolved; unproven equivalence was not assumed and scores are provisional.",) if unresolved else ()
        divergent = tuple(
            pair.interpretation_ids for pair in evidence.relationships
            if pair.kind is RelationshipKind.VERIFIED_DIVERGENCE
            and all(class_of[item] in live_classes for item in pair.interpretation_ids)
        )
        best = None
        best_score = 0.0
        for key in sorted(ambiguities.keys() - answered):
            deadline.require_time()
            grouped: dict[str, set[str]] = {}
            for item in viable:
                grouped.setdefault(class_of[item], set()).add(candidates[item].decisions[key])
            supports = {group: frozenset(options) for group, options in grouped.items()}
            # Do not ask a question based solely on unproven differences.
            if not any(supports[class_of[left]] != supports[class_of[right]] for left, right in divergent):
                continue
            score = round(_information_gain(supports), 12)
            if score > best_score:  # Lexicographic ambiguity ID wins ties.
                best = key
                best_score = score

        deadline.require_time()
        if best is None:
            reason = ("No verified difference between remaining behavioral classes is available." if not divergent else
                      "No declared ambiguity separates the verified behaviors with positive information gain; revise the specification.")
            return Clarification(status="INCONCLUSIVE", viable_ids=viable, history=tuple(history),
                                 limitations=(*limitations, reason))

        branches = {item: candidates[item].decisions[best] for item in viable}
        witness_pair = next((
            (left, right) for left, right in divergent
            if left in branches and right in branches and branches[left] != branches[right]
        ), None)
        by_id = {item.id: item for item in spec.source_evidence}
        excerpts = sorted((by_id[item] for item in ambiguities[best].evidence), key=lambda span: (span.start, span.id))
        prompt = f"Which option did you intend for {best.replace('_', ' ').replace('-', ' ')}? Source: "
        prompt += " / ".join(span.quote for span in excerpts)
        if len(prompt) > MAX_TEXT_LENGTH:
            prompt = prompt[:MAX_TEXT_LENGTH - 1] + "…"
        return Clarification(
            status="QUESTION", viable_ids=viable, history=tuple(history), limitations=limitations,
            question=Question(ambiguity_id=best, options=tuple(sorted(set(branches.values()))),
                              prompt=prompt, witness_pair=witness_pair),
        )
