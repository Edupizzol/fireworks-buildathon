import { useMemo } from 'react';
import type { Evaluation } from '../exploration/api.ts';
import { examples } from '../fixtures/index.ts';
import { differingObservables } from '../prototype/format.ts';
import { CounterexamplePanel } from './CounterexamplePanel.tsx';
import { Icon } from './Icon.tsx';

/**
 * Before any analysis, show the committed, verified result for a preset whose text matches a fixture exactly.
 * It is labelled as precomputed and is never used in place of a live response.
 */
export default function OpeningPreview({ text }: { text: string }) {
  const example = examples.find(item => item.specification.source === text.trim());
  const view = useMemo(() => {
    if (!example) return null;
    const item = example.cases.find(entry => entry.id === example.presentation.counterexample.caseId)
      ?? example.cases.find(entry => entry.isCounterexample) ?? example.cases[0];
    if (!item) return null;
    const evaluations = example.specification.interpretations
      .map(interpretation => item.evaluations[interpretation.id])
      .filter((evaluation): evaluation is Evaluation => Boolean(evaluation));
    return { item, evaluations, differing: differingObservables(example.comparison.observables, evaluations) };
  }, [example]);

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
            <Icon name="flask" size={15} /> Verified offline result for this preset
          </h2>
          <p>
            Precomputed from committed fixtures, not a live analysis. Select <strong>Analyze requirement</strong> to
            run it against the backend.
          </p>
        </div>
        <a className="text-link" href={`?view=fixtures&example=${encodeURIComponent(example.id)}`}>
          Open the full verified example <Icon name="arrowRight" size={14} />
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
