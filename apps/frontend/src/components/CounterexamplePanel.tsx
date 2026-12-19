import type { Evaluation } from '../exploration/api.ts';
import type { InputValues, Specification, Value } from '../exploration/csl.ts';
import type { ExamplePresentation, StaticCase } from '../prototype/types.ts';
import { formatDisplayValueWithUnit, formatDomain, formatInputValue, formatInputs } from '../prototype/format.ts';
import { accentStyle } from '../prototype/theme.ts';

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
};

function valueFor(evaluation: Evaluation, observable: string): Value | undefined {
  return evaluation.outputs[observable];
}

export function CounterexamplePanel({
  specification, inputs, evaluations, differingObservables, observables,
  minimized = false, equivalentScope = false, presentation, cases, selectedCaseId, onSelectCase,
}: Props) {
  const canonicalCaseId = presentation?.counterexample.caseId;
  const isCanonical = !cases || !selectedCaseId || !canonicalCaseId || selectedCaseId === canonicalCaseId;
  const headline = equivalentScope
    ? 'No counterexample in the active scope'
    : isCanonical && presentation
      ? presentation.counterexample.headline
      : `${formatInputs(specification, inputs)}`;
  const detail = equivalentScope
    ? `The candidates are equivalent over the domain for ${observables.join(', ') || 'the selected observables'}. Individual outputs remain inspectable below.`
    : isCanonical && presentation
      ? presentation.counterexample.detail
      : differingObservables.length
        ? `Observables differ at this input: ${differingObservables.join(', ')}.`
        : 'All interpretations agree on the compared observables at this input.';

  const interpretationIndex = new Map(specification.interpretations.map((item, index) => [item.id, index]));

  return (
    <section className="panel counterexample-panel" aria-labelledby="counterexample-heading">
      <div className="panel-heading">
        <div>
          <p className="panel-kicker">Concrete witness</p>
          <h2 id="counterexample-heading">Shared counterexample</h2>
        </div>
        <div className="badge-row">
          <span className="witness-badge"><span aria-hidden="true">✓</span> Verified witness</span>
          {minimized ? <span className="minimized-badge"><span aria-hidden="true">↓</span> Minimized</span> : null}
          {equivalentScope ? <span className="equivalent-badge"><span aria-hidden="true">≡</span> Equivalent scope</span> : null}
        </div>
      </div>

      <div aria-live="polite">
        <h3 className="counterexample-headline">{headline}</h3>
        <p className="counterexample-detail">{detail}</p>
      </div>

      <div className="input-grid" aria-label="Counterexample inputs">
        {Object.entries(specification.inputs).map(([name, declaration]) => {
          const value = inputs[name];
          return (
            <div key={name} className="input-chip">
              <span className="input-chip__name">{name}</span>
              <span className="input-chip__value">
                {value === undefined ? '—' : formatInputValue(declaration, value)}
              </span>
              <span className="input-chip__unit">
                {declaration.kind === 'bool'
                  ? 'bool'
                  : `${formatDomain(declaration, specification.domains[name] ?? {})}`}
              </span>
            </div>
          );
        })}
      </div>

      {differingObservables.length && !equivalentScope ? (
        <div className="diff-summary" aria-label="Differing observables">
          {differingObservables.map(observable => (
            <div key={observable} className="diff-row">
              <span className="diff-row__name">{observable}</span>
              <span className="diff-badge"><span aria-hidden="true">≠</span> Differs</span>
              {evaluations.map(evaluation => {
                const value = valueFor(evaluation, observable);
                const index = interpretationIndex.get(evaluation.interpretation_id) ?? 0;
                return (
                  <span key={evaluation.interpretation_id} className="diff-value" style={accentStyle(index)}>
                    <span className="diff-value__id">{evaluation.interpretation_id}</span>
                    <span>{value ? formatDisplayValueWithUnit(value, presentation) : '—'}</span>
                  </span>
                );
              })}
            </div>
          ))}
        </div>
      ) : (
        <div className="agreement-summary" aria-label="Observable agreement">
          <span className="agree-badge"><span aria-hidden="true">=</span> Agrees</span>
          <span>
            {equivalentScope
              ? `No differing observable in ${observables.join(', ') || 'scope'}.`
              : 'All interpretations produce the same compared values at this input.'}
          </span>
        </div>
      )}

      {cases?.length && onSelectCase ? (
        <div className="case-strip" aria-label="Verified example cases">
          <div className="case-strip__head">
            <span className="case-strip__title">Verified cases</span>
            <span className="case-strip__hint">Select a case to update outputs and trace</span>
          </div>
          <div className="case-buttons">
            {cases.map(item => {
              const active = item.id === selectedCaseId;
              const differs = item.differingObservables.length > 0;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`case-button${active ? ' is-active' : ''}`}
                  aria-pressed={active}
                  title={item.label}
                  onClick={() => onSelectCase(item.id)}
                >
                  <span className={`case-button__mark${differs ? ' is-diff' : ' is-agree'}`} aria-hidden="true">
                    {differs ? '≠' : '='}
                  </span>
                  <span>{item.label}</span>
                  <span className="sr-only">{differs ? 'differs' : 'agrees'}</span>
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </section>
  );
}
