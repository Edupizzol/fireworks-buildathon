import { useMemo } from 'react';
import type { Evaluation } from '../exploration/api.ts';
import { workedExampleId } from '../exploration/presets.ts';
import { examples } from '../fixtures/index.ts';
import { differingObservables } from '../prototype/format.ts';
import type { StaticExample } from '../prototype/types.ts';
import { CounterexamplePanel } from './CounterexamplePanel.tsx';
import { Icon } from './Icon.tsx';

function heroCase(example: StaticExample) {
  const item = example.cases.find(entry => entry.id === example.presentation.counterexample.caseId)
    ?? example.cases.find(entry => entry.isCounterexample) ?? example.cases[0];
  if (!item) return null;
  const evaluations = example.specification.interpretations
    .map(interpretation => item.evaluations[interpretation.id])
    .filter((evaluation): evaluation is Evaluation => Boolean(evaluation));
  return { item, evaluations, differing: differingObservables(example.comparison.observables, evaluations) };
}

/**
 * Before any analysis, show a committed, verified offline result. Only text that matches a fixture exactly
 * is presented as "this preset"; any other text gets the worked example, labelled as a different requirement
 * and quoted in full, so it is never mistaken for an analysis of the editor's text. Never calls the backend.
 */
export default function OpeningPreview({ text }: { text: string }) {
  const match = examples.find(item => item.specification.source === text.trim());
  const example = match ?? examples.find(item => item.id === workedExampleId);
  const view = useMemo(() => (example ? heroCase(example) : null), [example]);

  if (!example || !view) {
    return (
      <section className="opening-empty" aria-labelledby="opening-heading">
        <h2 id="opening-heading">Find where readings of your requirement disagree</h2>
        <p>
          Analysis extracts the competing interpretations, asks the solver for one concrete input on which their
          outputs differ, and replays it step by step. Nothing is shown here until the analysis returns.
        </p>
      </section>
    );
  }

  return (
    <section className="opening-preview" aria-labelledby="opening-heading">
      <div className="opening-preview__bar">
        <div className="opening-preview__title">
          <h2 id="opening-heading">
            <Icon name="flask" size={15} />
            {match ? 'Verified offline result for this preset' : 'Worked example · a different requirement'}
          </h2>
          {match ? (
            <p>
              Precomputed from committed fixtures, not a live analysis. Select <strong>Analyze requirement</strong> to
              run it against the backend.
            </p>
          ) : (
            <>
              <p>
                Precomputed offline from committed fixtures. It is not a result for the requirement above; select{' '}
                <strong>Analyze requirement</strong> to analyze that one live.
              </p>
              <p className="opening-preview__source">
                <span>Worked example requirement</span> <q>{example.specification.source}</q>
              </p>
            </>
          )}
        </div>
        <a className="text-link" href={`?view=fixtures&example=${encodeURIComponent(example.id)}`}>
          {match ? 'Open the full verified example' : 'Open the full worked example'} <Icon name="arrowRight" size={14} />
        </a>
      </div>
      <CounterexamplePanel
        specification={example.specification}
        inputs={view.item.inputs}
        evaluations={view.evaluations}
        differingObservables={view.differing}
        observables={example.comparison.observables}
        minimized={example.presentation.counterexample.minimized}
        presentation={example.presentation}
        disagreementSummary={example.disagreementSummary}
      />
    </section>
  );
}
