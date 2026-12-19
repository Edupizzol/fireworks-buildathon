import { Icon } from './Icon.tsx';
import type { Specification } from '../exploration/csl.ts';
import type { ComparisonView, ExamplePresentation } from '../prototype/types.ts';
import { classFor } from '../prototype/comparison.ts';
import { evidenceIndexMap } from '../prototype/source.ts';
import { accentStyle } from '../prototype/theme.ts';

type Props = {
  specification: Specification;
  selectedId: string | null;
  onSelect: (id: string) => void;
  comparison?: ComparisonView;
  viableIds?: readonly string[];
  presentation?: ExamplePresentation;
};

export function BranchExplorer({ specification, selectedId, onSelect, comparison, presentation, viableIds }: Props) {
  const ambiguities = specification.ambiguities;
  const indexes = evidenceIndexMap(specification.source_evidence);

  return (
    <section className="panel" aria-labelledby="branches-heading">
      <div className="panel-heading">
        <h2 id="branches-heading">Branching decisions</h2>
        <span className="panel-meta">{ambiguities.length} ambiguity{ambiguities.length === 1 ? '' : 'ies'}</span>
      </div>

      {ambiguities.length ? (
        <div className="branch-grid">
          {ambiguities.map(ambiguity => (
            <article key={ambiguity.id} className="branch-column" aria-label={presentation?.ambiguityLabels[ambiguity.id] ?? ambiguity.id}>
              <div className="branch-column__title">
                <Icon name="split" size={14} />
                <span>{presentation?.ambiguityLabels[ambiguity.id] ?? ambiguity.id}</span>
              </div>
              <p className="branch-prompt">
                {presentation?.ambiguityPrompts[ambiguity.id] ?? `Choose one of ${ambiguity.options.length} options.`}
              </p>
              <p className="branch-evidence">
                Evidence: {ambiguity.evidence.map(id => `[${indexes.get(id) ?? '?'}] ${id}`).join(' · ')}
              </p>
              <div className="branch-options">
                {ambiguity.options.map(option => {
                  const matching = specification.interpretations
                    .map((interpretation, index) => ({ interpretation, index }))
                    .filter(({ interpretation }) => interpretation.decisions[ambiguity.id] === option);
                  return (
                    <div key={option} className="branch-option">
                      <div className="branch-option__label">
                        <span className="branch-line" aria-hidden="true" />
                        <span>{presentation?.optionLabels[`${ambiguity.id}.${option}`] ?? option}</span>
                      </div>
                      <div className="branch-chips">
                        {matching.length ? matching.map(({ interpretation, index }) => {
                          const selected = selectedId === interpretation.id;
                          const classInfo = classFor(comparison, interpretation.id);
                          return (
                            <button
                              key={interpretation.id}
                              type="button"
                              className={`branch-chip${selected ? ' is-selected' : ''}`}
                              style={accentStyle(index)}
                              aria-pressed={selected}
                              disabled={viableIds !== undefined && !viableIds.includes(interpretation.id)}
                              aria-label={`Select interpretation ${interpretation.id}${presentation?.interpretationLabels[interpretation.id]?.name ? `: ${presentation.interpretationLabels[interpretation.id].name}` : ''}`}
                              onClick={() => onSelect(interpretation.id)}
                            >
                              <span className="branch-chip__dot" aria-hidden="true" />
                              <span>{presentation?.interpretationLabels[interpretation.id]?.name ?? interpretation.id}</span>
                              {classInfo ? <span className="branch-chip__class">class {classInfo.index + 1}</span> : null}
                              {selected ? <Icon name="check" size={13} /> : null}
                            </button>
                          );
                        }) : (
                          <span className="unused-branch">No interpretation uses this option</span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p className="empty-note">This specification declares no ambiguities, so there is a single branch.</p>
      )}
    </section>
  );
}
