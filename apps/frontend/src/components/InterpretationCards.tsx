import type { Specification } from '../exploration/csl.ts';
import type { ComparisonView, ExamplePresentation } from '../prototype/types.ts';
import { classFor } from '../prototype/comparison.ts';
import { accentStyle } from '../prototype/theme.ts';

type Props = {
  specification: Specification;
  selectedId: string | null;
  onSelect: (id: string) => void;
  comparison?: ComparisonView;
  presentation?: ExamplePresentation;
  viableIds?: readonly string[];
};

export function InterpretationCards({
  specification, selectedId, onSelect, comparison, presentation, viableIds,
}: Props) {
  const interpretations = specification.interpretations;

  return (
    <section className="panel" aria-labelledby="interpretations-heading">
      <div className="panel-heading">
        <div>
          <p className="panel-kicker">Candidate readings</p>
          <h2 id="interpretations-heading">Interpretations</h2>
        </div>
        <span className="panel-meta">{interpretations.length} candidate{interpretations.length === 1 ? '' : 's'}</span>
      </div>

      {interpretations.length ? (
        <div className="interpretation-grid">
          {interpretations.map((interpretation, index) => {
            const label = presentation?.interpretationLabels[interpretation.id];
            const classInfo = classFor(comparison, interpretation.id);
            const selected = selectedId === interpretation.id;
            const viable = !viableIds || viableIds.includes(interpretation.id);
            const decisions = Object.entries(interpretation.decisions);
            const outputs = Object.keys(interpretation.results);
            const classSize = classInfo?.group.member_ids.length ?? 1;

            return (
              <button
                key={interpretation.id}
                type="button"
                className={`interpretation-card${selected ? ' is-selected' : ''}${viable ? '' : ' is-eliminated'}`}
                style={accentStyle(index)}
                aria-pressed={selected}
                disabled={!viable}
                onClick={() => onSelect(interpretation.id)}
              >
                <span className="interpretation-card__top">
                  <span className="interpretation-id">{interpretation.id}</span>
                  <span className="interpretation-name">{label?.name ?? `Interpretation ${interpretation.id}`}</span>
                  {selected ? <span className="selected-flag"><span aria-hidden="true">✓</span> Selected</span> : null}
                </span>

                <span className="interpretation-rule">
                  {label?.rule ?? `Assigns ${decisions.length} decision${decisions.length === 1 ? '' : 's'} and produces ${outputs.join(', ') || 'no outputs'}.`}
                </span>

                {decisions.length ? (
                  <span className="decision-list">
                    {decisions.map(([ambiguityId, optionId]) => (
                      <span
                        key={ambiguityId}
                        className="decision-chip"
                        title={presentation?.ambiguityPrompts[ambiguityId]}
                      >
                        <span className="decision-chip__key">{presentation?.ambiguityLabels[ambiguityId] ?? ambiguityId}</span>
                        <span className="decision-chip__value">
                          {presentation?.optionLabels[`${ambiguityId}.${optionId}`] ?? optionId}
                        </span>
                      </span>
                    ))}
                  </span>
                ) : null}

                <span className="interpretation-card__footer">
                  <span className="class-chip">
                    {classInfo ? `Class ${classInfo.index + 1}` : 'No class'}
                    {classSize > 1 ? <span className="class-chip__equivalent"> · ≡ {classSize} equivalent</span> : null}
                  </span>
                  <span>{viable ? 'Inspect trace →' : 'Eliminated by clarification'}</span>
                </span>
              </button>
            );
          })}
        </div>
      ) : (
        <p className="empty-note">No interpretations are declared in this specification.</p>
      )}
    </section>
  );
}
