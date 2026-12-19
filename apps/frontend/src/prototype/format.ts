import type { Declaration, Domain, Expression, InputValues, Scalar, Specification, Value } from '../exploration/csl.ts';
import type { ExamplePresentation } from './types.ts';
import { formatInput } from '../exploration/inputs.ts';

export function formatValue(value: Value): string {
  if (value.kind === 'bool') return value.value ? 'true' : 'false';
  if (value.kind === 'decimal' && value.scale !== undefined && value.unit !== undefined) {
    return String(formatInput({ kind: 'decimal', unit: value.unit, scale: value.scale }, value.value));
  }
  return String(value.value);
}

export function formatInputValue(decl: Declaration, value: Scalar): string {
  return String(formatInput(decl, value));
}

export function formatDomain(decl: Declaration, domain: Domain): string {
  if (decl.kind === 'bool') return 'false | true';
  if (domain.min === undefined || domain.max === undefined) return 'unbounded';
  if (decl.kind === 'decimal') {
    return `${formatInput(decl, domain.min)}–${formatInput(decl, domain.max)} ${decl.unit}`;
  }
  return `${domain.min}–${domain.max} ${decl.unit}`;
}

export function formatValueWithUnit(value: Value): string {
  const rendered = formatValue(value);
  if (value.kind === 'bool') return rendered;
  return value.unit ? `${rendered} ${value.unit}` : rendered;
}

/**
 * Render a value for presentation. Unit display metadata lives in fixture data
 * so core components stay domain-independent.
 */
export function formatDisplayValue(value: Value, presentation?: ExamplePresentation): string {
  if (value.kind === 'bool') return formatValue(value);
  const display = value.unit ? presentation?.unitDisplay?.[value.unit] : undefined;
  if (!display || value.kind !== 'int' || !Number.isFinite(display.divisor) || display.divisor <= 0) {
    return formatValue(value);
  }
  const decimals = display.decimals ?? 2;
  const negative = value.value < 0;
  const absolute = Math.abs(value.value);
  const whole = Math.floor(absolute / display.divisor);
  const remainder = absolute % display.divisor;
  const fraction = decimals > 0
    ? `.${String(remainder).padStart(decimals, '0').slice(0, decimals)}`
    : '';
  return `${negative ? '-' : ''}${display.prefix ?? ''}${whole.toLocaleString('en-US')}${fraction}${display.suffix ?? ''}`;
}

export function displayUnit(value: Value, presentation?: ExamplePresentation): string | null {
  if (value.kind === 'bool') return null;
  const display = value.unit ? presentation?.unitDisplay?.[value.unit] : undefined;
  if (display && value.kind === 'int') return null;
  return value.unit ?? null;
}

export function formatDisplayValueWithUnit(value: Value, presentation?: ExamplePresentation): string {
  const rendered = formatDisplayValue(value, presentation);
  const unit = displayUnit(value, presentation);
  return unit ? `${rendered} ${unit}` : rendered;
}

export function sameValue(left: Value, right: Value): boolean {
  if (left.kind === 'bool' || right.kind === 'bool') {
    return left.kind === right.kind && left.value === right.value;
  }
  if (left.kind !== right.kind || left.value !== right.value || left.unit !== right.unit) return false;
  if (left.kind === 'decimal' && right.kind === 'decimal') return left.scale === right.scale;
  return true;
}

export function differingObservables(
  observables: readonly string[],
  evaluations: readonly { outputs: Readonly<Record<string, Value>> }[],
): string[] {
  if (evaluations.length < 2) return [];
  return observables.filter(name => {
    const values = evaluations.map(evaluation => evaluation.outputs[name]).filter((value): value is Value => Boolean(value));
    return values.length > 1 && values.some(value => !sameValue(value, values[0]));
  });
}

export function formatInputs(specification: Specification, inputs: InputValues): string {
  return Object.entries(specification.inputs).map(([name, decl]) => {
    const value = inputs[name];
    return value === undefined ? `${name}=—` : `${name}=${formatInput(decl, value)}`;
  }).join(', ');
}

export function formatObservableList(observables: readonly string[]): string {
  return observables.join(' + ');
}

export function formatElapsed(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return '<0.1 ms';
  return ms >= 10 ? `${ms.toFixed(0)} ms` : `${ms.toFixed(1)} ms`;
}

export function describeTracePath(specification: Specification, path: string): string {
  const definition = /^\/definitions\/(\d+)\/expr(.*)$/.exec(path);
  if (definition) {
    const item = specification.definitions[Number(definition[1])];
    return `definition ${item?.id ?? definition[1]}${definition[2]}`;
  }
  const result = /^\/interpretations\/(\d+)\/results\/([^/]+)(.*)$/.exec(path);
  if (result) {
    const item = specification.interpretations[Number(result[1])];
    return `${item?.id ?? result[1]} · ${result[2]}${result[3]}`;
  }
  return path;
}

export function formatExpression(expression: Expression): string {
  switch (expression.type) {
    case 'const': {
      if (expression.kind === 'bool') return String(expression.value);
      const scale = expression.kind === 'decimal' ? `@1e-${expression.scale}` : '';
      return `${String(expression.value)} ${expression.unit}${scale}`;
    }
    case 'var': return `var(${expression.name})`;
    case 'ref': return `ref(${expression.id})`;
    case 'neg': return `-(${formatExpression(expression.arg)})`;
    case 'abs': return `abs(${formatExpression(expression.arg)})`;
    case 'not': return `not(${formatExpression(expression.arg)})`;
    case 'mul_const': return `(${formatExpression(expression.arg)} * ${expression.factor})`;
    case 'div_const': return `div(${formatExpression(expression.arg)}, ${expression.divisor}) → scale ${expression.target_scale} · ${expression.mode}`;
    case 'round': return `round(${formatExpression(expression.arg)}, ${expression.step}, ${expression.mode})`;
    case 'floor': return `floor(${formatExpression(expression.arg)}, ${expression.step})`;
    case 'ceil': return `ceil(${formatExpression(expression.arg)}, ${expression.step})`;
    case 'ite': return `if (${formatExpression(expression.condition)}) then ${formatExpression(expression.then_expr)} else ${formatExpression(expression.else_expr)}`;
    default: {
      const symbol: Record<string, string> = {
        add: '+', sub: '-', min: 'min', max: 'max', and: 'and', or: 'or', implies: 'implies', xor: 'xor',
        eq: '==', neq: '!=', gt: '>', gte: '>=', lt: '<', lte: '<=',
      };
      return `(${formatExpression(expression.left)} ${symbol[expression.type] ?? expression.type} ${formatExpression(expression.right)})`;
    }
  }
}
