import { useMemo } from 'react';
import type { Specification } from '../exploration/csl.ts';
import type { ExamplePresentation } from '../prototype/types.ts';
import { evidenceIndexMap, segmentSource } from '../prototype/source.ts';
import { Icon } from './Icon.tsx';

type Props = {
  source: string;
  evidence: Specification['source_evidence'];
  ambiguities: Specification['ambiguities'];
  selectedEvidenceId?: string | null;
  onSelectEvidence?: (id: string) => void;
  presentation?: ExamplePresentation;
};

export function RequirementText({
  source, evidence, ambiguities, selectedEvidenceId, onSelectEvidence, presentation,
}: Props) {
  const segments = useMemo(() => segmentSource(source, evidence), [source, evidence]);
  const indexes = useMemo(() => evidenceIndexMap(evidence), [evidence]);
  const selectedEvidence = selectedEvidenceId ? evidence.find(item => item.id === selectedEvidenceId) : undefined;
  const linkedAmbiguities = selectedEvidence
    ? ambiguities.filter(ambiguity => ambiguity.evidence.includes(selectedEvidence.id))
    : [];

  return (
    <div className="requirement-block">
      <p className="requirement-text">
        {segments.map((segment, index) => {
          if (!segment.evidenceIds.length) return <span key={index}>{segment.text}</span>;
          const primaryId = segment.evidenceIds[0];
          const segmentIndexes = segment.evidenceIds
            .map(id => indexes.get(id))
            .filter((value): value is number => value !== undefined);
          const label = `Highlighted evidence ${segmentIndexes.join(', ')}: ${segment.text}`;
          const content = (
            <>
              {segment.text}
              <span className="source-highlight__index" aria-hidden="true">[{segmentIndexes.join(',')}]</span>
            </>
          );
          if (!onSelectEvidence) {
            return <mark key={index} className="source-highlight" title={label}>{content}</mark>;
          }
          const selected = segment.evidenceIds.includes(selectedEvidenceId ?? '');
          return (
            <button
              key={index}
              type="button"
              className={`source-highlight${selected ? ' is-selected' : ''}`}
              aria-pressed={selected}
              aria-label={label}
              title={label}
              onClick={() => onSelectEvidence(primaryId)}
            >
              {content}
            </button>
          );
        })}
      </p>

      {selectedEvidence ? (
        <div className="evidence-callout" aria-live="polite">
          <div className="evidence-callout__head">
            <span className="evidence-index">[{indexes.get(selectedEvidence.id)}]</span>
            <span className="evidence-callout__id">{selectedEvidence.id}</span>
            <span className="evidence-callout__span">span {selectedEvidence.start}–{selectedEvidence.end}</span>
          </div>
          <blockquote className="evidence-callout__quote">{selectedEvidence.quote}</blockquote>
          {linkedAmbiguities.length ? (
            <ul className="evidence-callout__ambiguities">
              {linkedAmbiguities.map(ambiguity => (
                <li key={ambiguity.id}>
                  <Icon name="split" size={14} />
                  <strong>{presentation?.ambiguityLabels[ambiguity.id] ?? ambiguity.id}</strong>
                  <span> — {presentation?.ambiguityPrompts[ambiguity.id] ?? `Options: ${ambiguity.options.join(', ')}`}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {ambiguities.length ? (
        <ul className="ambiguity-list" aria-label="Detected ambiguities">
          {ambiguities.map(ambiguity => {
            const evidenceIds = ambiguity.evidence;
            const label = presentation?.ambiguityLabels[ambiguity.id] ?? ambiguity.id;
            const prompt = presentation?.ambiguityPrompts[ambiguity.id] ?? `Choose one of ${ambiguity.options.length} options.`;
            const selected = Boolean(selectedEvidenceId && evidenceIds.includes(selectedEvidenceId));
            return (
              <li key={ambiguity.id}>
                <button
                  type="button"
                  className={`ambiguity-chip${selected ? ' is-selected' : ''}`}
                  aria-pressed={selected}
                  onClick={() => onSelectEvidence?.(evidenceIds[0])}
                  disabled={!onSelectEvidence}
                >
                  <span className="ambiguity-chip__label">
                    <Icon name="split" size={14} />
                    Ambiguous: {label}
                    <span className="ambiguity-chip__evidence" aria-label={`evidence ${evidenceIds.map(id => indexes.get(id) ?? '?').join(' and ')}`}>
                      {evidenceIds.map(id => `[${indexes.get(id) ?? '?'}]`).join('')}
                    </span>
                  </span>
                  <span className="ambiguity-chip__prompt">{prompt}</span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
