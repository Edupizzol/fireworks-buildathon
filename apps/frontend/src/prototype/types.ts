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
  /** Optional plain-language question that frames the canonical case. */
  question?: string;
  /** Optional per-interpretation reasoning for the canonical case only. */
  reasoning?: Readonly<Record<string, string>>;
}>;

export type ValueTone = 'positive' | 'negative' | 'neutral';

/** Explicit labels for boolean fields. Without this metadata booleans render as true/false. */
export type BooleanLabels = Readonly<{
  true: string;
  false: string;
  tones?: Readonly<{ true?: ValueTone; false?: ValueTone }>;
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
  /** Authored framing of one canonical case; committed fixtures only, never derived for live analyses. */
  counterexample?: CounterexamplePresentation;
  notes: readonly string[];
  /** Optional readable names for input and output fields, keyed by CSL name. */
  inputLabels?: Readonly<Record<string, string>>;
  outputLabels?: Readonly<Record<string, string>>;
  /** Optional boolean labels keyed by `inputs.<name>` or `outputs.<name>`. */
  booleanLabels?: Readonly<Record<string, BooleanLabels>>;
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
  presentation: ExamplePresentation & { readonly counterexample: CounterexamplePresentation };
  cases: readonly StaticCase[];
  alternateScopes: readonly AlternateScope[];
  /** Full CS-09 report with verified original and minimized witnesses, including CS-03 traces. */
  report?: Comparison;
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
