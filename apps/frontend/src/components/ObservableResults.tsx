import { useId } from 'react';
import type { Evaluation } from '../exploration/api.ts';
import type { Specification, Value } from '../exploration/csl.ts';
import type { ExamplePresentation } from '../prototype/types.ts';
import { fieldLabel, formatDisplayValueWithUnit, formatFieldValue, formatValue, sameValue } from '../prototype/format.ts';
import { accentStyle } from '../prototype/theme.ts';
import { Icon } from './Icon.tsx';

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

function rawValue(value: Value): string {
  if (value.kind === 'bool') return formatValue(value);
  return `${value.value}${value.unit ? ` ${value.unit}` : ''}${value.kind === 'decimal' ? ` @${value.scale}` : ''}`;
}

export function ObservableResults({
  specification, evaluations, selectedId, onSelect, observables, presentation,
}: Props) {
  const headingId = useId();
  const evaluationById = new Map(evaluations.map(evaluation => [evaluation.interpretation_id, evaluation]));
  const interpretations = specification.interpretations;
  const primary = observables.filter(name => Object.hasOwn(specification.outputs, name));
  const secondary = Object.keys(specification.outputs).filter(name => !primary.includes(name));
  const rows = [...primary.map(name => ({ name, compared: true })), ...secondary.map(name => ({ name, compared: false }))];

  return (
    <section className="panel" aria-labelledby={headingId}>
      <div className="panel-heading">
        <h2 id={headingId}>Results</h2>
        <span className="panel-meta">Compared: {primary.map(name => fieldLabel(presentation, 'outputs', name)).join(', ') || 'none'}</span>
      </div>

      {rows.length ? (
        <div className="table-scroll">
          <table className="results-table">
            <thead>
              <tr>
                <th scope="col">Output</th>
                {interpretations.map((interpretation, index) => {
                  const label = presentation?.interpretationLabels[interpretation.id]?.name ?? interpretation.id;
                  const selected = selectedId === interpretation.id;
                  return (
                    <th key={interpretation.id} scope="col" style={accentStyle(index)}>
                      {onSelect ? (
                        <button
                          type="button"
                          className={`column-select${selected ? ' is-selected' : ''}`}
                          aria-pressed={selected}
                          aria-label={`Select interpretation ${interpretation.id}: ${label}`}
                          onClick={() => onSelect(interpretation.id)}
                        >
                          <span className="id-dot" aria-hidden="true" />
                          {label}
                        </button>
                      ) : (
                        <span className="column-select"><span className="id-dot" aria-hidden="true" />{label}</span>
                      )}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rows.map(({ name, compared }) => {
                const values = interpretations.map(item => evaluationById.get(item.id)?.outputs[name]);
                const present = values.filter((value): value is Value => Boolean(value));
                const differs = present.length > 1 && present.some(value => !sameValue(value, present[0]));
                return (
                  <tr
                    key={name}
                    className={`observable-row${differs ? ' is-different' : ''}${compared ? '' : ' is-secondary'}`}
                    data-observable={name}
                  >
                    <th scope="row">
                      <span className="observable-name">{fieldLabel(presentation, 'outputs', name)}</span>
                      <span className="observable-meta">
                        <code>{name}</code> · {typeLabel(specification, name)}
                        {compared ? ' · compared' : ' · not compared'}
                      </span>
                      <span className={`observable-status observable-status--${differs ? 'differs' : 'agrees'}`}>
                        <Icon name={differs ? 'notEqual' : 'equal'} size={12} />
                        {differs ? 'Differs' : 'Agrees'}
                      </span>
                    </th>
                    {values.map((value, index) => (
                      <td key={interpretations[index].id} title={value ? rawValue(value) : undefined}>
                        {value ? (
                          value.kind === 'bool' ? (
                            <>
                              <span className="result-value">{formatFieldValue(value, presentation, 'outputs', name)}</span>
                              {formatFieldValue(value, presentation, 'outputs', name) !== formatValue(value)
                                ? <span className="result-raw">{formatValue(value)}</span>
                                : null}
                            </>
                          ) : <span className="result-value">{formatDisplayValueWithUnit(value, presentation)}</span>
                        ) : <span className="result-empty">—</span>}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="empty-note">No outputs are declared for this specification.</p>
      )}
      {rows.some(({ name }) => specification.outputs[name]?.kind === 'decimal') ? (
        <p className="panel-footnote">Decimal values are exact scaled ticks. Hover a value to see its raw CSL form.</p>
      ) : null}
    </section>
  );
}
