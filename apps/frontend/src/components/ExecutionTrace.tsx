import type { Evaluation } from '../exploration/api.ts';
import type { Interpretation, Specification } from '../exploration/csl.ts';
import { describeTracePath, formatExpression, formatValueWithUnit } from '../prototype/format.ts';

type Props = {
  specification: Specification;
  interpretation: Interpretation | null;
  evaluation: Evaluation | null;
  caseLabel?: string;
  loading?: boolean;
};

export function ExecutionTrace({
  specification, interpretation, evaluation, caseLabel, loading = false,
}: Props) {
  return (
    <section className="panel" aria-labelledby="trace-heading">
      <div className="panel-heading">
        <div>
          <p className="panel-kicker">Intermediate calculations</p>
          <h2 id="trace-heading">Execution trace</h2>
        </div>
        <span className="panel-meta">
          {interpretation ? `${interpretation.id}${caseLabel ? ` · ${caseLabel}` : ''}` : 'No candidate selected'}
        </span>
      </div>

      {loading ? (
        <p className="empty-note">Loading evaluation…</p>
      ) : !interpretation || !evaluation ? (
        <p className="empty-note">Select an interpretation and a case to inspect its execution trace.</p>
      ) : (
        <>
          <p className="trace-summary">
            <span className="trace-summary__id">{interpretation.id}</span>
            <span>{evaluation.trace.length} evaluated steps</span>
            <span>{Object.keys(evaluation.outputs).length} outputs</span>
            <span>postorder completion</span>
          </p>

          <details className="disclosure" open>
            <summary>Step-by-step trace</summary>
            {evaluation.trace.length ? (
              <div className="trace-scroll">
                <table className="trace-table">
                  <thead>
                    <tr>
                      <th scope="col">#</th>
                      <th scope="col">Path</th>
                      <th scope="col">Op</th>
                      <th scope="col">Result</th>
                      <th scope="col">Branch / reference</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evaluation.trace.map((step, index) => {
                      const notes: string[] = [];
                      if (step.selected) notes.push(`branch: ${step.selected}`);
                      if (step.reference) notes.push(`ref ${step.reference} · ${step.cached ? 'cached' : 'computed'}`);
                      if (step.short_circuit) notes.push('short-circuit');
                      const rowClass = [
                        step.selected ? 'trace-step--branch' : '',
                        step.reference ? 'trace-step--ref' : '',
                        step.short_circuit ? 'trace-step--short' : '',
                      ].filter(Boolean).join(' ');
                      return (
                        <tr key={`${step.path}-${index}`} className={rowClass}>
                          <td data-label="#">{index + 1}</td>
                          <td data-label="Path">
                            <span className="trace-path">{describeTracePath(specification, step.path)}</span>
                            <span className="trace-pointer">{step.path}</span>
                          </td>
                          <td data-label="Op"><span className="op-chip">{step.op}</span></td>
                          <td data-label="Result">
                            <span className="trace-result">{formatValueWithUnit(step.result)}</span>
                            <span className="trace-kind">{step.result.kind}</span>
                          </td>
                          <td data-label="Branch / reference">
                            {notes.length ? (
                              <span className="trace-notes">
                                {notes.map(note => <span key={note} className="trace-tag">{note}</span>)}
                              </span>
                            ) : (
                              <span className="trace-none">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty-note">No trace steps are available for this evaluation.</p>
            )}
          </details>

          <details className="disclosure">
            <summary>Output expressions ({Object.keys(interpretation.results).length})</summary>
            <ul className="expression-list">
              {Object.entries(interpretation.results).map(([name, expression]) => (
                <li key={name}>
                  <span className="expression-list__name">{name}</span>
                  <span className="expression-list__eq"> = </span>
                  <code>{formatExpression(expression)}</code>
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
    </section>
  );
}
