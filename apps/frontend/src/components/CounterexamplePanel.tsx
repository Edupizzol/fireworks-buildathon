import type { Evaluation } from '../exploration/api.ts';
import type { InputValues, Specification, Value } from '../exploration/csl.ts';
import type { ExamplePresentation, StaticCase } from '../prototype/types.ts';
import {
  booleanLabel,
  fieldLabel,
  formatDisplayValue,
  formatDomainDisplay,
  formatFieldValue,
  inputValue,
  numericSpread,
  displayUnit,
} from '../prototype/format.ts';
import { accentStyle } from '../prototype/theme.ts';
import { Icon } from './Icon.tsx';

type Props = {
  specification: Specification;
  inputs: InputValues;
  evaluations: readonly Evaluation[];
  differingObservables: readonly string[];
  observables: readonly string[];
  minimized?: boolean;
  equivalentScope?: boolean;
  presentation?: ExamplePresentation;
  cases?: readonly StaticCase[];
  selectedCaseId?: string;
  onSelectCase?: (id: string) => void;
  /** Optional one-line summary of how widely the readings disagree over the domain. */
  disagreementSummary?: string;
  /** What the shown input is: an authored verified example (default) or an independent solver witness. */
  flag?: string;
};

function ValueText({ value, name, presentation }: { value: Value; name: string; presentation?: ExamplePresentation }) {
  if (value.kind === 'bool') {
    const labelled = booleanLabel(presentation, 'outputs', name, value.value);
    return (
      <span className={`outcome-value outcome-value--${labelled?.tone ?? 'neutral'}`}>
        <Icon name={value.value ? 'check' : 'x'} size={28} />
        <span>{labelled?.label ?? String(value.value)}</span>
      </span>
    );
  }
  const unit = displayUnit(value, presentation);
  return (
    <span className="outcome-value outcome-value--neutral">
      <span>{formatDisplayValue(value, presentation)}</span>
      {unit ? <span className="outcome-value__unit">{unit}</span> : null}
    </span>
  );
}

export function CounterexamplePanel({
  specification,
  inputs,
  evaluations,
  differingObservables,
  observables,
  minimized = false,
  equivalentScope = false,
  presentation,
  cases,
  selectedCaseId,
  onSelectCase,
  disagreementSummary,
  flag = 'Verified example',
}: Props) {
  const authored = presentation?.counterexample;
  const isCanonical = !cases || !selectedCaseId || !authored || selectedCaseId === authored.caseId;
  const canonical = isCanonical ? authored : undefined;
  const differs = differingObservables.length > 0 && !equivalentScope;
  const readableInputs = Object.entries(specification.inputs).map(([name, declaration]) => {
    const value = inputs[name];
    return {
      name,
      label: fieldLabel(presentation, 'inputs', name),
      value: value === undefined ? '—' : formatFieldValue(inputValue(declaration, value), presentation, 'inputs', name),
      domain: formatDomainDisplay(declaration, specification.domains[name] ?? {}, presentation),
    };
  });

  const headline = equivalentScope
    ? 'No counterexample in the active scope'
    : canonical
      ? (canonical.question ?? canonical.headline)
      : (() => {
        const at = readableInputs
          .map(item => `${item.label}${specification.inputs[item.name]?.kind === 'bool' ? ':' : ''} ${item.value}`).join(', ');
        if (!at) return differs ? 'The readings disagree' : 'The readings agree';
        return differs ? `At ${at}, the readings disagree` : `At ${at}, the readings agree`;
      })();
  const detail = equivalentScope
    ? `The interpretations are equivalent over the whole domain for ${observables.map(name => fieldLabel(presentation, 'outputs', name)).join(', ') || 'the selected outputs'}.`
    : canonical
      ? canonical.detail
      : differs
        ? `${differingObservables.map(name => fieldLabel(presentation, 'outputs', name)).join(', ')} differs at this input.`
        : 'All interpretations produce the same compared values at this input.';

  const primary = (differs ? differingObservables[0] : undefined) ?? observables[0];
  const secondary = observables.filter(name => name !== primary);
  const interpretationIndex = new Map(specification.interpretations.map((item, index) => [item.id, index]));
  const ordered = [...evaluations].sort(
    (left, right) =>
      (interpretationIndex.get(left.interpretation_id) ?? 0) - (interpretationIndex.get(right.interpretation_id) ?? 0),
  );
  const primaryValues = primary
    ? ordered.map(evaluation => evaluation.outputs[primary]).filter((value): value is Value => Boolean(value))
    : [];
  const spread = differs ? numericSpread(primaryValues, presentation) : null;
  const reasoning = !equivalentScope ? canonical?.reasoning : undefined;

  return (
    <section className="disagreement" aria-label="Verified counterexample">
      <div className="disagreement__main">
        <div className="disagreement__lead">
          <h2 className="disagreement__question" aria-live="polite">
            {headline}
          </h2>

          <div className="input-row" aria-label="Counterexample inputs">
            {readableInputs.map(item => (
              <span key={item.name} className="input-chip" title={`${item.name} · domain ${item.domain}`}>
                <span className="input-chip__name">{item.label}</span>
                <span className="input-chip__value">{item.value}</span>
              </span>
            ))}
            {!equivalentScope ? (
              <span className="verify-flag" title="Replayed by the reference interpreter and confirmed by the solver.">
                <Icon name="check" size={14} /> {flag}
              </span>
            ) : (
              <span className="verify-flag verify-flag--equivalent">
                <Icon name="equal" size={14} /> Equivalent scope
              </span>
            )}
            {minimized && !equivalentScope ? (
              <span
                className="verify-flag verify-flag--quiet"
                title="The solver proved this is the smallest disagreeing input."
              >
                <Icon name="arrowDown" size={14} /> Minimized
              </span>
            ) : null}
          </div>
        </div>

        <div
          className={`outcome-grid outcome-grid--${Math.min(ordered.length, 4)}`}
          aria-label={
            primary ? `${fieldLabel(presentation, 'outputs', primary)} by interpretation` : 'Results by interpretation'
          }
        >
          {ordered.map(evaluation => {
            const index = interpretationIndex.get(evaluation.interpretation_id) ?? 0;
            const label =
              presentation?.interpretationLabels[evaluation.interpretation_id]?.name ?? evaluation.interpretation_id;
            const value = primary ? evaluation.outputs[primary] : undefined;
            return (
              <article
                key={evaluation.interpretation_id}
                className={`outcome${differs ? ' is-different' : ''}`}
                style={accentStyle(index)}
                aria-label={`${label}: ${value && primary ? formatFieldValue(value, presentation, 'outputs', primary) : 'no value'}`}
              >
                <span className="outcome__name">
                  <span className="id-dot" aria-hidden="true" />
                  {label}
                </span>
                {reasoning?.[evaluation.interpretation_id] ? (
                  <span className="outcome__reasoning">{reasoning[evaluation.interpretation_id]}</span>
                ) : null}
                {value && primary ? (
                  <ValueText value={value} name={primary} presentation={presentation} />
                ) : (
                  <span className="outcome__empty">No value at this input</span>
                )}
                {secondary.length ? (
                  <span className="outcome__secondary">
                    {secondary.map(name => {
                      const other = evaluation.outputs[name];
                      return (
                        <span key={name}>
                          {fieldLabel(presentation, 'outputs', name)}{' '}
                          <strong>{other ? formatFieldValue(other, presentation, 'outputs', name) : '—'}</strong>
                        </span>
                      );
                    })}
                  </span>
                ) : null}
              </article>
            );
          })}
        </div>

        <div className="disagreement__verdict">
          <div className={`verdict${differs ? ' verdict--differs' : ' verdict--agrees'}`}>
            <span className="verdict__mark">
              <Icon name={differs ? 'notEqual' : 'equal'} size={16} />
              {differs
                ? `${differingObservables.map(name => fieldLabel(presentation, 'outputs', name)).join(', ')} differs${spread ? ` by up to ${spread}` : ''}`
                : 'Same result'}
            </span>
            <span className="verdict__detail">{detail}</span>
          </div>
          {disagreementSummary && !equivalentScope ? (
            <p className="disagreement__scope">{disagreementSummary}</p>
          ) : null}
        </div>
      </div>

      {cases?.length && onSelectCase ? (
        <div className="case-strip" role="group" aria-labelledby="case-strip-label">
          <span id="case-strip-label" className="case-strip__title">
            Try another verified input
          </span>
          <div className="case-buttons">
            {cases.map(item => {
              const active = item.id === selectedCaseId;
              const caseDiffers = item.differingObservables.length > 0;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`case-button${active ? ' is-active' : ''}`}
                  aria-pressed={active}
                  onClick={() => onSelectCase(item.id)}
                >
                  <span className={`case-button__mark${caseDiffers ? ' is-diff' : ' is-agree'}`}>
                    <Icon name={caseDiffers ? 'notEqual' : 'equal'} size={13} />
                  </span>
                  <span>{item.label}</span>
                  <span className="sr-only">
                    {caseDiffers ? ', interpretations differ' : ', interpretations agree'}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </section>
  );
}
