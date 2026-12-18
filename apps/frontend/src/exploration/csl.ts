// Browser wire types for the Python-owned CSL v1 contract (see CONTRACTS.md).
export type Scalar = number | boolean;
export type InputValues = Readonly<Record<string, Scalar>>;
export type Declaration =
  | { readonly kind: 'bool' }
  | { readonly kind: 'int'; readonly unit: string }
  | { readonly kind: 'decimal'; readonly unit: string; readonly scale: number };
export type Domain = { readonly min: number; readonly max: number } | { readonly min?: never; readonly max?: never };
export type Value =
  | (Extract<Declaration, { kind: 'bool' }> & { readonly value: boolean })
  | (Exclude<Declaration, { kind: 'bool' }> & { readonly value: number });
type Rounding = 'HALF_UP' | 'HALF_EVEN' | 'FLOOR' | 'CEIL' | 'TRUNCATE';
export type Expression = Readonly<
  | ({ type: 'const' } & Value)
  | { type: 'var'; name: string }
  | { type: 'ref'; id: string }
  | { type: 'add' | 'sub' | 'min' | 'max' | 'and' | 'or' | 'implies' | 'xor' | 'eq' | 'neq' |
      'gt' | 'gte' | 'lt' | 'lte'; left: Expression; right: Expression }
  | { type: 'neg' | 'abs' | 'not'; arg: Expression }
  | { type: 'mul_const'; arg: Expression; factor: number }
  | { type: 'div_const'; arg: Expression; divisor: number; target_scale: number; mode: Rounding }
  | { type: 'ite'; condition: Expression; then_expr: Expression; else_expr: Expression }
  | { type: 'round'; arg: Expression; step: number; mode: Rounding }
  | { type: 'floor' | 'ceil'; arg: Expression; step: number }
>;
export type Interpretation = Readonly<{
  id: string;
  decisions: Readonly<Record<string, string>>;
  results: Readonly<Record<string, Expression>>;
}>;
export type Specification = Readonly<{
  csl_version: 'csl/1';
  source: string;
  inputs: Readonly<Record<string, Declaration>>;
  domains: Readonly<Record<string, Domain>>;
  outputs: Readonly<Record<string, Declaration>>;
  observables: readonly string[];
  assumptions: readonly Readonly<{ id: string; text: string; origin: 'fixture' | 'source' | 'user_confirmed' }>[];
  source_evidence: readonly Readonly<{ id: string; start: number; end: number; quote: string }>[];
  definitions: readonly Readonly<{ id: string; expr: Expression }>[];
  ambiguities: readonly Readonly<{ id: string; options: readonly string[]; evidence: readonly string[] }>[];
  interpretations: readonly Interpretation[];
}>;
export type Provenance = Readonly<{
  csl_version: 'csl/1';
  records: readonly Readonly<{
    id: string;
    kind: 'threshold' | 'rate' | 'unit' | 'condition' | 'assumption';
    evidence_id: string;
    definition_id?: string;
    interpretation_id?: string;
    output?: string;
    ast_path?: readonly number[];
    note?: string;
  }>[];
}>;
