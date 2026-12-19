import type { Evaluation } from '../exploration/api.ts';
import type { Specification, Value } from '../exploration/csl.ts';
import type { ExamplePresentation } from '../prototype/types.ts';
import { displayUnit, formatDisplayValue, formatDisplayValueWithUnit, sameValue } from '../prototype/format.ts';
import { accentStyle } from '../prototype/theme.ts';

type Props = {
  specification: Specification;
  evaluations: readonly Evaluation[];
  selectedId: string | null;
  onSelect?: (id: string) => void;
  observables: readonly string[];
  presentation?: ExamplePresentation;
};

function typeLabel(specification: Specification, name: string): string {
  const declaration = specification.outputs[name];
  if (!declaration) return 'undeclared';
  if (declaration.kind === 'bool') return 'bool';
  if (declaration.kind === 'decimal') return `decimal · ${declaration.unit} · scale ${declaration.scale}`;
  return `int · ${declaration.unit}`;
}

function booleanGlyph(value: Value): string {
  if (value.kind !== 'bool') return '';
  return value.value ? '✓' : '✕';
}

export function ObservableResults({
  specification, evaluations, selectedId, onSelect, observables, presentation,
}: Props) {
  const evaluationById = new Map(evaluations.map(evaluation => [evaluation.interpretation_id, evaluation]));
  const interpretations = specification.interpretations;
  const primary = observables.filter(name => Object.hasOwn(specification.outputs, name));
  const secondary = Object.keys(specification.outputs).filter(name => !primary.includes(name));

  return (
    <section className="panel" aria-labelledby="results-heading">
      <div className="panel-heading">
        <div>
          <p className="panel-kicker">Output comparison</p>
          <h2 id="results-heading">Observable results</h2>
        </div>
        <span className="panel-meta">Scope: {primary.join(' + ') || 'none'}</span>
      </div>

      {primary.length ? primary.map(observable => {
        const values = interpretations.map(item => evaluationById.get(item.id)?.outputs[observable]);
        const present = values.filter((value): value is Value => Boolean(value));
        const differs = present.length > 1 && present.some(value => !sameValue(value, present[0]));
        const declaration = specification.outputs[observable];
        return (
          <div key={observable} className="observable-block">
            <div className="observable-header">
              <span className="observable-name">{observable}</span>
              <span className="observable-type">{typeLabel(specification, observable)}</span>
              <span className={`observable-status observable-status--${differs ? 'differs' : 'agrees'}`}>
                <span aria-hidden="true">{differs ? '≠' : '='}</span> {differs ? 'Differs' : 'Agrees'}
              </span>
            </div>
            <div className="result-grid">
              {interpretations.map((interpretation, index) => {
                const evaluation = evaluationById.get(interpretation.id);
                const value = evaluation?.outputs[observable];
                const selected = selectedId === interpretation.id;
                const label = presentation?.interpretationLabels[interpretation.id]?.name;
                const content = (
                  <>
                    <span className="result-cell__head">
                      <span className="result-cell__id">{interpretation.id}</span>
                      <span>{label ?? `Interpretation ${interpretation.id}`}</span>
                    </span>
                    {value ? (
                      <span className="result-cell__value">
                        {value.kind === 'bool' ? (
                          <span className={`value-glyph value-glyph--${value.value ? 'true' : 'false'}`} aria-hidden="true">
                            {booleanGlyph(value)}
                          </span>
                        ) : null}
                        <span>{formatDisplayValue(value, presentation)}</span>
                        {displayUnit(value, presentation) ? <span className="result-cell__unit">{displayUnit(value, presentation)}</span> : null}
                      </span>
                    ) : (
                      <span className="result-cell__empty">No evaluation at this input</span>
                    )}
                    <span className="result-cell__flags">
                      {selected ? <span className="flag flag--selected">✓ Selected</span> : null}
                      {differs && value ? <span className="flag flag--differs">≠ Differs</span> : null}
                      {!differs && value ? <span className="flag flag--agrees">= Agrees</span> : null}
                    </span>
                  </>
                );
                const className = `result-cell${selected ? ' is-selected' : ''}${differs ? ' is-different' : ''}`;
                return onSelect ? (
                  <button
                    key={interpretation.id}
                    type="button"
                    className={className}
                    style={accentStyle(index)}
                    aria-pressed={selected}
                    aria-label={`Select interpretation ${interpretation.id}${label ? `: ${label}` : ''}`}
                    onClick={() => onSelect(interpretation.id)}
                  >
                    {content}
                  </button>
                ) : (
                  <div key={interpretation.id} className={className} style={accentStyle(index)}>
                    {content}
                  </div>
                );
              })}
            </div>
            {declaration?.kind === 'decimal' ? (
              <p className="observable-footnote">Decimal values are exact scaled ticks rendered at scale {declaration.scale}.</p>
            ) : null}
          </div>
        );
      }) : (
        <p className="empty-note">No observables are declared for comparison.</p>
      )}

      {secondary.length ? (
        <details className="disclosure secondary-outputs">
          <summary>Additional outputs ({secondary.length}) — not in comparison scope</summary>
          <div className="table-scroll">
            <table className="secondary-table">
              <thead>
                <tr>
                  <th scope="col">Output</th>
                  {interpretations.map(interpretation => (
                    <th key={interpretation.id} scope="col">{interpretation.id}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {secondary.map(output => (
                  <tr key={output}>
                    <th scope="row">{output}<span className="secondary-type">{typeLabel(specification, output)}</span></th>
                    {interpretations.map(interpretation => {
                      const value = evaluationById.get(interpretation.id)?.outputs[output];
                      return <td key={interpretation.id}>{value ? formatDisplayValueWithUnit(value, presentation) : '—'}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
    </section>
  );
}
