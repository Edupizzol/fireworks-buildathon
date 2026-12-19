import type { InputValues, Value } from '../exploration/csl.ts';

export type Simulation = Readonly<{
  interpretation_ids: readonly [string, string];
  seed: number;
  distribution: 'independent_uniform_with_replacement_v1';
  sample_count: number;
  disagreement_count: number;
  disagreement_frequency: string;
  observables: Readonly<Record<string, { disagreements: number } & (
    | { kind: 'bool'; false_to_true: number; true_to_false: number }
    | { kind: 'int' | 'decimal'; unit: string; signed_total: string; signed_mean: string; largest_absolute_deviation: string }
  )>>;
  examples: readonly Readonly<{
    sample: number;
    inputs: InputValues;
    outputs: readonly [Readonly<Record<string, Value>>, Readonly<Record<string, Value>>];
    differing_observables: readonly string[];
  }>[];
}>;
