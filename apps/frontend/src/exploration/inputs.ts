import type { Declaration, Domain, InputValues, Scalar, Specification } from './csl.ts';

export type InputDraft = string | boolean;
export type InputIssue = 'missing' | 'invalid' | 'precision' | 'unsafe_integer' | 'out_of_domain';
export type ParsedInputs =
  | { readonly status: 'ready'; readonly values: InputValues }
  | { readonly status: 'blocked'; readonly issues: Readonly<Record<string, InputIssue>> };

const MAX_TICKS = BigInt(Number.MAX_SAFE_INTEGER);

export function parseInput(decl: Declaration, domain: Domain, draft?: InputDraft): Scalar | InputIssue {
  if (draft === undefined || draft === '') return 'missing';
  if (decl.kind === 'bool') return typeof draft === 'boolean' ? draft : 'invalid';
  if (typeof draft !== 'string') return 'invalid';

  const match = (decl.kind === 'decimal' ? /^([+-]?)(\d*)(?:\.(\d+))?$/ : /^([+-]?)(\d+)$/).exec(draft);
  if (!match || match[0] !== draft) return 'invalid';
  const [, sign, whole, fraction = ''] = match;
  if (!whole && !fraction) return 'invalid';
  const scale = decl.kind === 'decimal' ? decl.scale : 0;
  if (fraction.length > scale) return 'precision';
  // Concatenate digits in base 10; never multiply a binary float by the scale.
  const digits = (whole + fraction.padEnd(scale, '0')).replace(/^0+/, '') || '0';
  if (digits.length > 16) return 'unsafe_integer';
  const magnitude = BigInt(digits);
  if (magnitude > MAX_TICKS) return 'unsafe_integer';
  const ticks = Number(sign === '-' ? -magnitude : magnitude);
  return domain.min !== undefined && (ticks < domain.min || ticks > domain.max) ? 'out_of_domain' : ticks;
}

export function formatInput(decl: Declaration, value: Scalar): InputDraft {
  if (decl.kind === 'bool' && typeof value === 'boolean') return value;
  if (decl.kind === 'bool' || typeof value !== 'number' || !Number.isSafeInteger(value)) {
    throw new TypeError('Expected a CSL value matching the declaration.');
  }
  if (decl.kind === 'int') return String(value);
  const digits = String(Math.abs(value)).padStart(decl.scale + 1, '0');
  return `${value < 0 ? '-' : ''}${digits.slice(0, -decl.scale)}.${digits.slice(-decl.scale)}`;
}

export function parseInputs(
  spec: Pick<Specification, 'inputs' | 'domains'>,
  drafts: Readonly<Partial<Record<string, InputDraft>>>,
): ParsedInputs {
  const values: Record<string, Scalar> = {};
  const issues: Record<string, InputIssue> = {};
  for (const [name, decl] of Object.entries(spec.inputs)) {
    const parsed = parseInput(decl, spec.domains[name], Object.hasOwn(drafts, name) ? drafts[name] : undefined);
    if (typeof parsed === 'string') issues[name] = parsed;
    else values[name] = parsed;
  }
  return Object.keys(issues).length ? { status: 'blocked', issues } : { status: 'ready', values };
}
