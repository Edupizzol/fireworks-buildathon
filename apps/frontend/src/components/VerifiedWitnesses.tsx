import { useId, useState } from 'react';
import type { Comparison } from '../exploration/api.ts';
import type { InputValues, Specification } from '../exploration/csl.ts';
import { CounterexamplePanel } from './CounterexamplePanel.tsx';
import { Disclosure } from './Disclosure.tsx';
import { ObservableResults } from './ObservableResults.tsx';
import { ExecutionTrace } from './ExecutionTrace.tsx';

export function VerifiedWitnesses({ specification, comparison, onLoad }: {
  specification: Specification; comparison: Comparison; onLoad: (inputs: InputValues) => void;
}) {
  const selectId = useId();
  const [index, setIndex] = useState(0);
  const choices = comparison.pairs.flatMap(pair => {
    if (pair.status !== 'DIVERGENT' || !pair.counterexample) return [];
    const label = pair.interpretation_ids.join(' ↔ ');
    const original = { label: `${label} · original`, witness: pair.counterexample, minimized: false };
    return pair.minimization?.minimality_proven && pair.minimization.selected
      ? [original, { label: `${label} · proven minimum`, witness: pair.minimization.selected, minimized: true }]
      : [original];
  });
  const choice = choices[index] ?? choices[0];
  if (!choice) {
    const equivalent = comparison.pairs.length > 0 && !comparison.unresolved_pairs.length &&
      comparison.pairs.every(pair => pair.status === 'EQUIVALENT_WITHIN_DOMAIN');
    return (
      <section className="panel">
        <h2>{equivalent ? 'No disagreement within the compared domain' : 'No verified counterexample reported'}</h2>
        <p>{equivalent ? 'Agreement is limited to the declared bounds and compared outputs; it does not resolve intent.'
          : 'An absent witness does not establish agreement. Check comparison statuses and scope below.'}</p>
      </section>
    );
  }
  return (
    <div className="witnesses">
      <CounterexamplePanel specification={specification} observables={comparison.observables}
        inputs={choice.witness.inputs} evaluations={choice.witness.evaluations}
        differingObservables={choice.witness.differing_observables} minimized={choice.minimized} />
      <div className="workbench-actions">
        <label htmlFor={selectId}>Verified witness</label>
        <select id={selectId} value={index} onChange={event => setIndex(Number(event.target.value))}>
          {choices.map(({ label }, i) => <option key={label} value={i}>{label}</option>)}
        </select>
        <button className="case-button" type="button" onClick={() => onLoad(choice.witness.inputs)}>Use witness inputs</button>
      </div>
      <Disclosure title="All witness outputs" hint={choice.label}>
        <ObservableResults specification={specification} evaluations={choice.witness.evaluations}
          selectedId={null} observables={comparison.observables} />
      </Disclosure>
      <Disclosure title="Witness traces" hint={choice.label}>
        {choice.witness.evaluations.map(evaluation => (
          <ExecutionTrace key={evaluation.interpretation_id} specification={specification} evaluation={evaluation}
            interpretation={specification.interpretations.find(item => item.id === evaluation.interpretation_id) ?? null} />
        ))}
      </Disclosure>
    </div>
  );
}
