import type { Comparison, Evaluation, Pair } from '../exploration/api.ts';
import type { InputValues, Specification } from '../exploration/csl.ts';

/** Static CS-06 presentation metadata. Domain wording lives here, not in components. */
export type InterpretationPresentation = Readonly<{
  name: string;
  rule: string;
}>;

export type CounterexamplePresentation = Readonly<{
  label: string;
  headline: string;
  detail: string;
  minimized: boolean;
  caseId: string;
}>;

export type UnitDisplay = Readonly<{
  divisor: number;
  prefix?: string;
  suffix?: string;
  decimals?: number;
}>;

export type ExamplePresentation = Readonly<{
  unitDisplay?: Readonly<Record<string, UnitDisplay>>;
  ambiguityLabels: Readonly<Record<string, string>>;
  ambiguityPrompts: Readonly<Record<string, string>>;
  optionLabels: Readonly<Record<string, string>>;
  interpretationLabels: Readonly<Record<string, InterpretationPresentation>>;
  counterexample: CounterexamplePresentation;
  notes: readonly string[];
}>;

/** A compact view of CS-09 pair evidence for the static workbench. */
export type ComparisonPairView = Readonly<{
  interpretation_ids: readonly [string, string];
  status: Pair['status'];
  timed_out: boolean;
  reason?: string;
  solver_elapsed_ms: number;
  counterexample_inputs?: InputValues;
  minimization?: Readonly<{ outcome: string; minimality_proven: boolean }>;
}>;

export type ComparisonView = Readonly<{
  scope_id: string;
  domains: Specification['domains'];
  observables: readonly string[];
  pairs: readonly ComparisonPairView[];
  classes: Comparison['classes'];
  relationships: Comparison['relationships'];
  unresolved_pairs: Comparison['unresolved_pairs'];
}>;

export type StaticCase = Readonly<{
  id: string;
  label: string;
  inputs: InputValues;
  isCounterexample: boolean;
  differingObservables: readonly string[];
  evaluations: Readonly<Record<string, Evaluation>>;
}>;

export type AlternateScope = Readonly<{
  id: string;
  label: string;
  note: string;
  observables: readonly string[];
  comparison: ComparisonView;
}>;

export type StaticExample = Readonly<{
  id: string;
  label: string;
  summary: string;
  domainSummary: string;
  disagreementSummary: string;
  specification: Specification;
  comparison: ComparisonView;
  presentation: ExamplePresentation;
  cases: readonly StaticCase[];
  alternateScopes: readonly AlternateScope[];
}>;

export type PairStateSample = Readonly<{
  id: string;
  label: string;
  status: Pair['status'];
  timed_out: boolean;
  reason: string;
  interpretation_ids: readonly [string, string];
  description: string;
}>;

export type StaticFixtureData = Readonly<{
  generatedFrom: string;
  examples: readonly StaticExample[];
  stateSamples: readonly PairStateSample[];
}>;
