import type { Specification } from '../exploration/csl.ts';
import type { ExamplePresentation } from '../prototype/types.ts';
import { evidenceIndexMap } from '../prototype/source.ts';

type Props = {
  specification: Specification;
  selectedEvidenceId?: string | null;
  onSelectEvidence?: (id: string) => void;
  onSelectInterpretation?: (id: string) => void;
  presentation?: ExamplePresentation;
};

export function EvidencePanel({
  specification, selectedEvidenceId, onSelectEvidence, onSelectInterpretation, presentation,
}: Props) {
  const indexes = evidenceIndexMap(specification.source_evidence);

  return (
    <section className="panel" aria-labelledby="evidence-heading">
      <div className="panel-heading">
        <div>
          <p className="panel-kicker">Source grounding</p>
          <h2 id="evidence-heading">Source evidence</h2>
        </div>
        <span className="panel-meta">{specification.source_evidence.length} span{specification.source_evidence.length === 1 ? '' : 's'}</span>
      </div>

      {specification.source_evidence.length ? (
        <div className="evidence-list">
          {specification.source_evidence.map(evidence => {
            const selected = selectedEvidenceId === evidence.id;
            const linkedAmbiguities = specification.ambiguities.filter(ambiguity => ambiguity.evidence.includes(evidence.id));
            const body = (
              <>
                <span className="evidence-head">
                  <span className="evidence-index">[{indexes.get(evidence.id)}]</span>
                  <span>{evidence.id}</span>
                  <span>span {evidence.start}–{evidence.end}</span>
                </span>
                <span className="evidence-quote">“{evidence.quote}”</span>
              </>
            );
            return (
              <article key={evidence.id} className={`evidence-item${selected ? ' is-selected' : ''}`}>
                {onSelectEvidence ? (
                  <button
                    type="button"
                    className="evidence-button"
                    aria-pressed={selected}
                    aria-label={`Select evidence ${evidence.id}: ${evidence.quote}`}
                    onClick={() => onSelectEvidence(evidence.id)}
                  >
                    {body}
                  </button>
                ) : (
                  <div className="evidence-button">{body}</div>
                )}
                {linkedAmbiguities.length ? (
                  <div className="evidence-links">
                    {linkedAmbiguities.map(ambiguity => (
                      <div key={ambiguity.id} className="evidence-ambiguity">
                        <span className="ambiguity-symbol" aria-hidden="true">◆</span>
                        <strong>{presentation?.ambiguityLabels[ambiguity.id] ?? ambiguity.id}</strong>
                        <span className="evidence-ambiguity__resolutions">
                          {specification.interpretations.map(interpretation => {
                            const option = interpretation.decisions[ambiguity.id];
                            if (!option) return null;
                            const optionLabel = presentation?.optionLabels[`${ambiguity.id}.${option}`] ?? option;
                            return onSelectInterpretation ? (
                              <button
                                key={interpretation.id}
                                type="button"
                                className="evidence-resolution"
                                onClick={() => onSelectInterpretation(interpretation.id)}
                              >
                                {interpretation.id}: {optionLabel}
                              </button>
                            ) : (
                              <span key={interpretation.id} className="evidence-resolution">
                                {interpretation.id}: {optionLabel}
                              </span>
                            );
                          })}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      ) : (
        <p className="empty-note">No source evidence spans are declared.</p>
      )}
    </section>
  );
}
