import { useId, useState } from 'react';
import type { Comparison } from '../exploration/api.ts';
import type { InputValues, Specification } from '../exploration/csl.ts';
import { witnessChoices, type WitnessVersion } from '../prototype/divergence.ts';
import { CounterexamplePanel } from './CounterexamplePanel.tsx';
import { Disclosure } from './Disclosure.tsx';
import { ObservableResults } from './ObservableResults.tsx';
import { ExecutionTrace } from './ExecutionTrace.tsx';

export function VerifiedWitnesses({ specification, comparison, onLoad, pairIndex, onPairChange, version = 'original' }: {
  specification: Specification; comparison: Comparison; onLoad: (inputs: InputValues) => void;
  /** Optional controlled pair selection, shared with the divergence explorer. */
  pairIndex?: number; onPairChange?: (index: number) => void;
  /** Which witness of the selected pair to show; falls back to the original when no minimized witness exists. */
  version?: WitnessVersion;
}) {
  const selectId = useId();
  const [localIndex, setLocalIndex] = useState(0);
  const choices = witnessChoices(comparison);
  const index = Math.min(pairIndex ?? localIndex, Math.max(choices.length - 1, 0));
  const selected = choices[index];
  if (!selected) {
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
  const minimized = version === 'minimized' && selected.minimized !== undefined;
  const witness = minimized && selected.minimized ? selected.minimized : selected.original;
  const label = `${selected.pair.interpretation_ids.join(' ↔ ')} · ${minimized ? 'minimized' : 'original'}`;
  const select = (next: number) => { setLocalIndex(next); onPairChange?.(next); };
  return (
    <div className="witnesses">
      <CounterexamplePanel specification={specification} observables={comparison.observables}
        inputs={witness.inputs} evaluations={witness.evaluations}
        differingObservables={witness.differing_observables} minimized={minimized && selected.minimalityProven} />
      <div className="workbench-actions">
        <label htmlFor={selectId}>Verified witness</label>
        <select id={selectId} value={index} onChange={event => select(Number(event.target.value))}>
          {choices.map(({ pair }, i) => <option key={pair.interpretation_ids.join('~')} value={i}>{pair.interpretation_ids.join(' ↔ ')}</option>)}
        </select>
        <button className="case-button" type="button" onClick={() => onLoad(witness.inputs)}>Use witness inputs</button>
      </div>
      <Disclosure title="All witness outputs" hint={label}>
        <ObservableResults specification={specification} evaluations={witness.evaluations}
          selectedId={null} observables={comparison.observables} />
      </Disclosure>
      <Disclosure title="Witness traces" hint={label}>
        {witness.evaluations.map(evaluation => (
          <ExecutionTrace key={evaluation.interpretation_id} specification={specification} evaluation={evaluation}
            interpretation={specification.interpretations.find(item => item.id === evaluation.interpretation_id) ?? null} />
        ))}
      </Disclosure>
    </div>
  );
}
