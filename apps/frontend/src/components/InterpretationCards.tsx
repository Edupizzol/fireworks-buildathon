import type { Specification } from '../exploration/csl.ts';
import type { ComparisonView, ExamplePresentation } from '../prototype/types.ts';
import { classFor } from '../prototype/comparison.ts';
import { accentStyle } from '../prototype/theme.ts';
import { Icon } from './Icon.tsx';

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
  const nameFor = (id: string) => presentation?.interpretationLabels[id]?.name ?? id;

  return (
    <section className="section" aria-labelledby="interpretations-heading">
      <div className="section-heading">
        <h2 id="interpretations-heading">Possible interpretations</h2>
        <p className="section-hint">Select one to follow its calculation in the details below.</p>
      </div>

      {interpretations.length ? (
        <div className={`interpretation-grid interpretation-grid--${Math.min(interpretations.length, 4)}`}>
          {interpretations.map((interpretation, index) => {
            const label = presentation?.interpretationLabels[interpretation.id];
            const classInfo = classFor(comparison, interpretation.id);
            const selected = selectedId === interpretation.id;
            const viable = !viableIds || viableIds.includes(interpretation.id);
            const decisions = Object.entries(interpretation.decisions);
            const outputs = Object.keys(interpretation.results);
            const equivalents = classInfo?.group.member_ids.filter(id => id !== interpretation.id) ?? [];

            return (
              <button
                key={interpretation.id}
                type="button"
                className={`interpretation-card${selected ? ' is-selected' : ''}${viable ? '' : ' is-eliminated'}`}
                style={accentStyle(index)}
                aria-pressed={selected}
                disabled={!viable}
                title={`Interpretation ${interpretation.id}`}
                onClick={() => onSelect(interpretation.id)}
              >
                <span className="interpretation-card__top">
                  <span className="id-dot" aria-hidden="true" />
                  <span className="interpretation-name">{label?.name ?? `Interpretation ${interpretation.id}`}</span>
                  {selected ? (
                    <span className="selected-flag"><Icon name="check" size={14} /> Selected</span>
                  ) : null}
                </span>

                <span className="interpretation-rule">
                  {label?.rule ?? `Assigns ${decisions.length} decision${decisions.length === 1 ? '' : 's'} and produces ${outputs.join(', ') || 'no outputs'}.`}
                </span>

                {decisions.length ? (
                  <span className="decision-list">
                    {decisions.map(([ambiguityId, optionId]) => (
                      <span key={ambiguityId} className="decision" title={presentation?.ambiguityPrompts[ambiguityId]}>
                        <span className="decision__key">{presentation?.ambiguityLabels[ambiguityId] ?? ambiguityId}</span>
                        <span className="decision__value">
                          {presentation?.optionLabels[`${ambiguityId}.${optionId}`] ?? optionId}
                        </span>
                      </span>
                    ))}
                  </span>
                ) : null}

                {equivalents.length ? (
                  <span className="interpretation-card__note">
                    Same results as {equivalents.map(nameFor).join(', ')} in this scope
                  </span>
                ) : null}
                {!viable ? <span className="interpretation-card__note">Eliminated by clarification</span> : null}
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
