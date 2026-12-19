import type { Comparison, Evaluation, Pair, Witness } from '../exploration/api.ts';
import type { Expression, Provenance, Specification } from '../exploration/csl.ts';
import { fieldLabel, sameValue } from './format.ts';
import type { ExamplePresentation } from './types.ts';

export type TraceStep = Evaluation['trace'][number];
export type SideStep = Readonly<{ step: TraceStep; index: number }>;
export type RowStatus = 'same' | 'value' | 'operation' | 'left-only' | 'right-only';
export type AlignedRow = Readonly<{
  /** Location shared by both readings: definition paths stay as-is, result paths drop the interpretation index. */
  key: string;
  left?: SideStep;
  right?: SideStep;
  status: RowStatus;
  /** True when the step belongs to the computation of an output that differs in this witness. */
  relevant: boolean;
}>;
export type DecisionDifference = Readonly<{
  ambiguityId: string;
  left: string;
  right: string;
  evidenceIds: readonly string[];
}>;
export type DivergenceAnalysis = Readonly<{
  rows: readonly AlignedRow[];
  /** Index into `rows` of the first relevant step where both readings evaluate the same location to different values. */
  firstDivergence: number | null;
  /** Matching relevant steps before the first divergence. */
  agreedBefore: number;
  differing: readonly string[];
  decisions: readonly DecisionDifference[];
}>;

const RESULT_PATH = /^\/interpretations\/(\d+)\/results\/([^/]+)(.*)$/;
const DEFINITION_PATH = /^\/definitions\/(\d+)\/expr(.*)$/;

export function stepKey(path: string): string {
  const result = RESULT_PATH.exec(path);
  return result ? `/results/${result[2]}${result[3]}` : path;
}

function children(expression: Expression): Expression[] {
  return Object.values(expression).filter(
    (value): value is Expression => value !== null && typeof value === 'object' && 'type' in value,
  );
}

function collectRefs(expression: Expression, into: Set<string>, definitions: Map<string, Expression>) {
  if (expression.type === 'ref') {
    if (into.has(expression.id)) return;
    into.add(expression.id);
    const target = definitions.get(expression.id);
    if (target) collectRefs(target, into, definitions);
    return;
  }
  for (const child of children(expression)) collectRefs(child, into, definitions);
}

/** Definitions an interpretation's listed outputs depend on, following references transitively. */
export function dependencies(specification: Specification, interpretationId: string, outputs: readonly string[]): Set<string> {
  const definitions = new Map(specification.definitions.map(item => [item.id, item.expr]));
  const interpretation = specification.interpretations.find(item => item.id === interpretationId);
  const ids = new Set<string>();
  for (const name of outputs) {
    const expression = interpretation?.results[name];
    if (expression) collectRefs(expression, ids, definitions);
  }
  return ids;
}

function relevance(specification: Specification, interpretationId: string, outputs: readonly string[]) {
  const index = specification.interpretations.findIndex(item => item.id === interpretationId);
  const definitionIndexes = new Set(
    [...dependencies(specification, interpretationId, outputs)]
      .map(id => specification.definitions.findIndex(item => item.id === id))
      .filter(value => value >= 0),
  );
  return (path: string) => {
    const result = RESULT_PATH.exec(path);
    if (result) return Number(result[1]) === index && outputs.includes(result[2]);
    const definition = DEFINITION_PATH.exec(path);
    return definition ? definitionIndexes.has(Number(definition[1])) : false;
  };
}

const CHILD_KEYS = ['condition', 'then_expr', 'else_expr', 'left', 'right', 'arg'] as const;

function child(expression: Expression, key: typeof CHILD_KEYS[number]): Expression | undefined {
  const value = (expression as Record<string, unknown>)[key];
  return value !== null && typeof value === 'object' && 'type' in value ? value as Expression : undefined;
}

export type Correspondence = Readonly<{ leftToRight: ReadonlyMap<string, string>; rightToLeft: ReadonlyMap<string, string> }>;

/**
 * Pair the distinct definitions two interpretations use at the same structural position, by walking both
 * output expressions in parallel and following references. Only references to different definitions that
 * the other reading never uses are paired; a definition is paired at most once (first position wins).
 */
export function correspondence(specification: Specification, leftId: string, rightId: string): Correspondence {
  const definitions = new Map(specification.definitions.map(item => [item.id, item.expr]));
  const left = specification.interpretations.find(item => item.id === leftId);
  const right = specification.interpretations.find(item => item.id === rightId);
  const leftToRight = new Map<string, string>();
  const rightToLeft = new Map<string, string>();
  if (!left || !right) return { leftToRight, rightToLeft };
  const outputs = Object.keys(left.results).filter(name => name in right.results);
  const leftDeps = dependencies(specification, leftId, outputs);
  const rightDeps = dependencies(specification, rightId, outputs);
  const walk = (a: Expression, b: Expression) => {
    if (a.type === 'ref' && b.type === 'ref') {
      if (a.id === b.id || leftToRight.has(a.id) || rightToLeft.has(b.id) || rightDeps.has(a.id) || leftDeps.has(b.id)) return;
      const nextA = definitions.get(a.id);
      const nextB = definitions.get(b.id);
      if (!nextA || !nextB) return;
      leftToRight.set(a.id, b.id);
      rightToLeft.set(b.id, a.id);
      walk(nextA, nextB);
      return;
    }
    if (a.type !== b.type) return;
    for (const key of CHILD_KEYS) {
      const x = child(a, key);
      const y = child(b, key);
      if (x && y) walk(x, y);
    }
  };
  for (const name of outputs) walk(left.results[name], right.results[name]);
  return { leftToRight, rightToLeft };
}

function keyer(specification: Specification, pairs: ReadonlyMap<string, string>, side: 'left' | 'right') {
  return (path: string) => {
    const definition = DEFINITION_PATH.exec(path);
    const id = definition ? specification.definitions[Number(definition[1])]?.id : undefined;
    const partner = id === undefined ? undefined : pairs.get(id);
    if (definition && id !== undefined && partner !== undefined) {
      const [l, r] = side === 'left' ? [id, partner] : [partner, id];
      return `/paired/${l}~${r}${definition[2]}`;
    }
    return stepKey(path);
  };
}

/**
 * Align two CS-03 traces by expression location, never by position, so asymmetric paths and different
 * trace lengths are preserved. Shared definitions match by path, outputs by name and relative path, and
 * distinct definitions used at the same structural position by `correspondence`. Steps only one reading
 * evaluates are kept as one-sided rows after the nearest preceding step of their own trace.
 */
export function alignTraces(specification: Specification, left: Evaluation, right: Evaluation): Omit<AlignedRow, 'relevant'>[] {
  const { leftToRight, rightToLeft } = correspondence(specification, left.interpretation_id, right.interpretation_id);
  const leftKey = keyer(specification, leftToRight, 'left');
  const rightKey = keyer(specification, rightToLeft, 'right');
  const rightByKey = new Map(right.trace.map((step, index) => [rightKey(step.path), { step, index }]));
  const leftKeys = new Set(left.trace.map(step => leftKey(step.path)));
  const rows: Omit<AlignedRow, 'relevant'>[] = left.trace.map((step, index) => {
    const key = leftKey(step.path);
    const match = rightByKey.get(key);
    if (!match) return { key, left: { step, index }, status: 'left-only' };
    const status: RowStatus = !sameValue(step.result, match.step.result) ? 'value'
      : step.op !== match.step.op ? 'operation' : 'same';
    return { key, left: { step, index }, right: match, status };
  });
  let insertAt = 0;
  right.trace.forEach((step, index) => {
    const key = rightKey(step.path);
    if (leftKeys.has(key)) {
      insertAt = rows.findIndex(row => row.key === key) + 1;
      return;
    }
    rows.splice(insertAt, 0, { key, right: { step, index }, status: 'right-only' });
    insertAt += 1;
  });
  return rows;
}

export function decisionDifferences(specification: Specification, leftId: string, rightId: string): DecisionDifference[] {
  const left = specification.interpretations.find(item => item.id === leftId);
  const right = specification.interpretations.find(item => item.id === rightId);
  if (!left || !right) return [];
  return specification.ambiguities.flatMap(ambiguity => {
    const a = left.decisions[ambiguity.id];
    const b = right.decisions[ambiguity.id];
    return a !== undefined && b !== undefined && a !== b
      ? [{ ambiguityId: ambiguity.id, left: a, right: b, evidenceIds: ambiguity.evidence }]
      : [];
  });
}

export function analyzeDivergence(
  specification: Specification,
  witness: Pick<Witness, 'evaluations' | 'differing_observables'>,
): DivergenceAnalysis {
  const [left, right] = witness.evaluations;
  const differing = witness.differing_observables;
  const leftRelevant = relevance(specification, left.interpretation_id, differing);
  const rightRelevant = relevance(specification, right.interpretation_id, differing);
  const rows: AlignedRow[] = alignTraces(specification, left, right).map(row => ({
    ...row,
    relevant: Boolean((row.left && leftRelevant(row.left.step.path)) || (row.right && rightRelevant(row.right.step.path))),
  }));
  let first = rows.findIndex(row => row.relevant && row.status === 'value');
  if (first < 0) first = rows.findIndex(row => row.relevant && row.status !== 'same');
  const firstDivergence = first < 0 ? null : first;
  const agreedBefore = firstDivergence === null ? 0
    : rows.slice(0, firstDivergence).filter(row => row.relevant && row.status === 'same').length;
  return {
    rows, firstDivergence, agreedBefore, differing,
    decisions: decisionDifferences(specification, left.interpretation_id, right.interpretation_id),
  };
}

/** Resolve a CS-03 trace path (a JSON pointer into the specification) to its expression node. */
export function nodeAtPath(specification: Specification, path: string): Expression | undefined {
  let current: unknown = specification;
  for (const raw of path.split('/').slice(1)) {
    const segment = raw.replace(/~1/g, '/').replace(/~0/g, '~');
    if (current === null || typeof current !== 'object') return undefined;
    current = Array.isArray(current) ? current[Number(segment)] : (current as Record<string, unknown>)[segment];
  }
  return current !== null && typeof current === 'object' && 'type' in current ? current as Expression : undefined;
}

const SEGMENT_LABELS: Readonly<Record<string, string>> = {
  left: 'left side', right: 'right side', arg: 'operand', condition: 'condition',
  then_expr: 'if true', else_expr: 'if false',
};

export type StepLocation = Readonly<{ owner: string; ownerKind: 'output' | 'definition'; detail: readonly string[] }>;

/** Human-readable location of a trace step. Uses presentation labels when declared, raw CSL names otherwise. */
export function describeLocation(specification: Specification, path: string, presentation?: ExamplePresentation): StepLocation {
  const result = RESULT_PATH.exec(path);
  const definition = DEFINITION_PATH.exec(path);
  const rest = (result?.[3] ?? definition?.[2] ?? '').split('/').filter(Boolean);
  const detail = rest.map(segment => SEGMENT_LABELS[segment] ?? segment);
  if (result) return { owner: fieldLabel(presentation, 'outputs', result[2]), ownerKind: 'output', detail };
  if (definition) {
    const id = specification.definitions[Number(definition[1])]?.id ?? definition[1];
    const output = definitionOutput(specification, id);
    return output
      ? { owner: fieldLabel(presentation, 'outputs', output), ownerKind: 'output', detail }
      : { owner: id.replace(/_/g, ' '), ownerKind: 'definition', detail };
  }
  return { owner: path, ownerKind: 'definition', detail: [] };
}

/** The output whose result is exactly `ref(id)` in some interpretation, if any: a declared name for the value. */
export function definitionOutput(specification: Specification, id: string): string | undefined {
  for (const interpretation of specification.interpretations) {
    for (const [name, expression] of Object.entries(interpretation.results)) {
      if (expression.type === 'ref' && expression.id === id) return name;
    }
  }
  return undefined;
}

const OPERATION_LABELS: Readonly<Record<string, string>> = {
  const: 'Constant', var: 'Read input', ref: 'Use shared value', add: 'Add', sub: 'Subtract',
  mul_const: 'Multiply', div_const: 'Divide', min: 'Smaller of', max: 'Larger of', neg: 'Negate', abs: 'Absolute value',
  round: 'Round', floor: 'Round down', ceil: 'Round up', ite: 'Choose branch',
  gt: 'Greater than?', gte: 'At least?', lt: 'Less than?', lte: 'At most?', eq: 'Equal?', neq: 'Different?',
  and: 'Both true?', or: 'Either true?', not: 'Not', implies: 'Implies', xor: 'Exactly one true?',
};

export function operationLabel(op: string): string {
  return OPERATION_LABELS[op] ?? op;
}

/** Root step of an output (the step whose value is the output itself). */
export function isOutputRoot(path: string): string | null {
  const result = RESULT_PATH.exec(path);
  return result && !result[3] ? result[2] : null;
}

/**
 * Source evidence explicitly linked to a step by an optional provenance sidecar. Only
 * `definition_id` and `interpretation_id` + `output` targets are used; nothing is inferred.
 */
export function stepEvidence(
  specification: Specification,
  provenance: Provenance | undefined,
  path: string,
  interpretationId: string,
): string[] {
  if (!provenance) return [];
  const result = RESULT_PATH.exec(path);
  const definition = DEFINITION_PATH.exec(path);
  const definitionId = definition ? specification.definitions[Number(definition[1])]?.id : undefined;
  const ids = provenance.records.filter(record =>
    (definitionId !== undefined && record.definition_id === definitionId) ||
    (result !== null && record.interpretation_id === interpretationId && record.output === result[2]),
  ).map(record => record.evidence_id);
  return [...new Set(ids)];
}

export type WitnessVersion = 'original' | 'minimized';
export type WitnessChoice = Readonly<{
  pair: Pair;
  original: Witness;
  minimized?: Witness;
  minimalityProven: boolean;
}>;

/** Divergent pairs with a verified original witness and, when CS-30 replayed one, its minimized witness. */
export function witnessChoices(comparison: Pick<Comparison, 'pairs'>): WitnessChoice[] {
  return comparison.pairs.flatMap(pair => {
    if (pair.status !== 'DIVERGENT' || !pair.counterexample) return [];
    const minimization = pair.minimization;
    const minimized = minimization?.selected && minimization.outcome !== 'REPLAY_FAILURE' ? minimization.selected : undefined;
    return [{ pair, original: pair.counterexample, minimized, minimalityProven: Boolean(minimized && minimization?.minimality_proven) }];
  });
}
