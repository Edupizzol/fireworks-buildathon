import type { ComparisonView } from '../prototype/types.ts';

/**
 * UI-only samples used to exercise UNKNOWN and UNSUPPORTED rendering. They are
 * not solver results for any domain fixture and are labelled as samples in UI.
 */
export const unknownUnsupportedComparison: ComparisonView = {
  scope_id: 'ui-state-sample',
  domains: {},
  observables: ['result'],
  pairs: [
    {
      interpretation_ids: ['A', 'B'],
      status: 'UNKNOWN',
      timed_out: true,
      reason: 'disagreement: pair deadline exhausted',
      solver_elapsed_ms: 2000,
    },
    {
      interpretation_ids: ['A', 'C'],
      status: 'UNSUPPORTED',
      timed_out: false,
      reason: 'expression outside the supported comparison fragment',
      solver_elapsed_ms: 0.4,
    },
  ],
  classes: [
    { representative_id: 'A', member_ids: ['A'] },
    { representative_id: 'B', member_ids: ['B'] },
    { representative_id: 'C', member_ids: ['C'] },
  ],
  relationships: [
    { interpretation_ids: ['A', 'B'], kind: 'UNRESOLVED' },
    { interpretation_ids: ['A', 'C'], kind: 'UNRESOLVED' },
  ],
  unresolved_pairs: [['A', 'B'], ['A', 'C']],
};
