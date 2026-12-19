import type { Specification } from '../exploration/csl.ts';
import type { BooleanLabels, ExamplePresentation, UnitDisplay } from './types.ts';

/**
 * Readable labels for a live analysis, derived only from CSL structure and naming conventions.
 * No domain vocabulary lives here: committed fixtures carry their own authored presentation.
 * Raw CSL names and values stay available in traces, tooltips and technical details.
 */

/** `free_delivery` → `Free delivery`; `maxRetryCount` → `Max retry count`. Unknown shapes pass through. */
export function humanize(identifier: string): string {
  const words = identifier
    .replace(/([a-z\d])([A-Z])/g, '$1 $2')
    .split(/[_\s-]+/)
    .filter(Boolean);
  if (!words.length) return identifier;
  const text = words.map(word => (word.length > 1 && word === word.toUpperCase() ? word : word.toLowerCase())).join(' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/**
 * Minor-unit currency convention used by CSL integer units: `<ISO 4217 code>_cent`.
 * Only codes the runtime recognises as currencies with two minor digits are formatted.
 */
export function currencyDisplay(unit: string): UnitDisplay | null {
  const match = /^([A-Z]{3})_cents?$/.exec(unit);
  if (!match) return null;
  try {
    const format = new Intl.NumberFormat('en-US', { style: 'currency', currency: match[1], currencyDisplay: 'narrowSymbol' });
    if (format.resolvedOptions().maximumFractionDigits !== 2) return null;
    const symbol = format.formatToParts(0).find(part => part.type === 'currency')?.value;
    if (!symbol) return null;
    return /^[A-Z]{2,}$/.test(symbol)
      ? { divisor: 100, decimals: 2, suffix: ` ${symbol}` }
      : { divisor: 100, decimals: 2, prefix: symbol };
  } catch {
    return null;
  }
}

const YES_NO: BooleanLabels = { true: 'Yes', false: 'No', tones: { true: 'neutral', false: 'neutral' } };

/** Short, unique interpretation names built from their decisions, falling back to their position. */
export function interpretationNames(specification: Specification): Record<string, string> {
  const ambiguityOrder = specification.ambiguities.map(item => item.id);
  const names = specification.interpretations.map(interpretation => {
    const decisions = Object.entries(interpretation.decisions)
      .sort(([left], [right]) => ambiguityOrder.indexOf(left) - ambiguityOrder.indexOf(right));
    return decisions.map(([, option]) => humanize(option)).join(' · ');
  });
  return Object.fromEntries(specification.interpretations.map((interpretation, index) => {
    const name = names[index];
    const unique = name && names.indexOf(name) === names.lastIndexOf(name);
    return [interpretation.id, unique ? name : `Interpretation ${index + 1}`];
  }));
}

export function derivePresentation(specification: Specification): ExamplePresentation {
  const names = interpretationNames(specification);
  const fields = (scope: 'inputs' | 'outputs') => Object.keys(specification[scope]);
  const units = new Set<string>();
  for (const declaration of [...Object.values(specification.inputs), ...Object.values(specification.outputs)]) {
    if (declaration.kind === 'int') units.add(declaration.unit);
  }
  const unitDisplay: Record<string, UnitDisplay> = {};
  for (const unit of units) {
    const display = currencyDisplay(unit);
    if (display) unitDisplay[unit] = display;
  }
  const booleanLabels: Record<string, BooleanLabels> = {};
  for (const scope of ['inputs', 'outputs'] as const) {
    for (const [name, declaration] of Object.entries(specification[scope])) {
      if (declaration.kind === 'bool') booleanLabels[`${scope}.${name}`] = YES_NO;
    }
  }
  return {
    unitDisplay,
    ambiguityLabels: Object.fromEntries(specification.ambiguities.map(item => [item.id, humanize(item.id)])),
    ambiguityPrompts: Object.fromEntries(specification.ambiguities.map(item => [
      item.id, `${item.options.map(humanize).join(' or ')}? The requirement does not say.`,
    ])),
    optionLabels: Object.fromEntries(specification.ambiguities.flatMap(item =>
      item.options.map(option => [`${item.id}.${option}`, humanize(option)]))),
    interpretationLabels: Object.fromEntries(specification.interpretations.map(interpretation => {
      const outputs = Object.keys(interpretation.results).map(humanize);
      return [interpretation.id, {
        name: names[interpretation.id],
        rule: outputs.length ? `Computes ${outputs.join(', ')}.` : 'Computes no outputs.',
      }];
    })),
    inputLabels: Object.fromEntries(fields('inputs').map(name => [name, humanize(name)])),
    outputLabels: Object.fromEntries(fields('outputs').map(name => [name, humanize(name)])),
    booleanLabels,
    notes: [],
  };
}
