import type { Comparison } from '../exploration/api.ts';
import type { ComparisonPairView, ComparisonView } from './types.ts';

/** Adapt the live CS-09 comparison shape to the compact workbench view. */
export function toComparisonView(comparison: Comparison): ComparisonView {
  const pairs: ComparisonPairView[] = comparison.pairs.map(pair => ({
    interpretation_ids: pair.interpretation_ids,
    status: pair.status,
    timed_out: pair.timed_out,
    ...(pair.reason !== undefined ? { reason: pair.reason } : {}),
    solver_elapsed_ms: pair.solver_elapsed_ms,
    ...(pair.counterexample ? { counterexample_inputs: pair.counterexample.inputs } : {}),
    ...(pair.minimization ? {
      minimization: {
        outcome: pair.minimization.outcome,
        minimality_proven: pair.minimization.minimality_proven,
      },
    } : {}),
  }));
  return {
    scope_id: comparison.scope_id,
    domains: comparison.domains,
    observables: comparison.observables,
    pairs,
    classes: comparison.classes,
    relationships: comparison.relationships,
    unresolved_pairs: comparison.unresolved_pairs,
  };
}

export type ComparisonTone = 'divergent' | 'equivalent' | 'unknown' | 'unsupported' | 'mixed';

export function comparisonTone(comparison: ComparisonView): ComparisonTone {
  const statuses = new Set(comparison.pairs.map(pair => pair.status));
  if (statuses.has('DIVERGENT')) return 'divergent';
  if (statuses.has('UNKNOWN') || statuses.has('UNSUPPORTED') || comparison.unresolved_pairs.length) {
    return statuses.size === 1 && statuses.has('UNKNOWN') ? 'unknown' : 'mixed';
  }
  if (statuses.size > 0 && [...statuses].every(status => status === 'EQUIVALENT_WITHIN_DOMAIN')) {
    return 'equivalent';
  }
  return 'mixed';
}

export function classFor(comparison: ComparisonView | undefined, interpretationId: string) {
  if (!comparison) return undefined;
  const index = comparison.classes.findIndex(group => group.member_ids.includes(interpretationId));
  return index === -1 ? undefined : { index, group: comparison.classes[index] };
}
