import { Icon } from './Icon.tsx';
import type { Specification } from '../exploration/csl.ts';
import type { AlternateScope, ComparisonView, ExamplePresentation, PairStateSample } from '../prototype/types.ts';
import { comparisonTone } from '../prototype/comparison.ts';
import { formatDomainDisplay, formatElapsed, formatInputs } from '../prototype/format.ts';
import { StatusBadge } from './StatusBadge.tsx';

export type ScopeOption = AlternateScope;

type Props = {
  specification: Specification;
  comparison: ComparisonView;
  scopeOptions?: readonly ScopeOption[];
  activeScopeId?: string;
  onScopeChange?: (id: string) => void;
  selectedId?: string | null;
  onSelectInterpretation?: (id: string) => void;
  stateSamples?: readonly PairStateSample[];
  presentation?: ExamplePresentation;
};

function toneLabel(comparison: ComparisonView): { symbol: string; label: string; tone: string } {
  const tone = comparisonTone(comparison);
  if (tone === 'divergent') return { symbol: '≠', label: 'Verified divergence', tone };
  if (tone === 'equivalent') return { symbol: '≡', label: 'Equivalent within domain', tone };
  if (tone === 'unknown') return { symbol: '?', label: 'Unknown', tone };
  return { symbol: '?', label: 'Mixed / unresolved', tone: 'mixed' };
}

export function ComparisonPanel({
  specification, comparison, scopeOptions, activeScopeId, onScopeChange,
  selectedId, onSelectInterpretation, stateSamples, presentation,
}: Props) {
  const nameFor = (id: string) => presentation?.interpretationLabels[id]?.name ?? id;
  const summary = toneLabel(comparison);
  const activeScope = scopeOptions?.find(option => option.id === activeScopeId);

  return (
    <section className="panel" aria-labelledby="comparison-heading">
      <div className="panel-heading">
        <h2 id="comparison-heading">Comparison & equivalence</h2>
        <span className={`comparison-summary comparison-summary--${summary.tone}`}>
          <span aria-hidden="true">{summary.symbol}</span> {summary.label}
        </span>
      </div>

      {scopeOptions?.length && scopeOptions.length > 1 && onScopeChange ? (
        <>
          <div className="scope-control" role="group" aria-label="Comparison observable scope">
            {scopeOptions.map(option => {
              const active = option.id === activeScopeId;
              return (
                <button
                  key={option.id}
                  type="button"
                  className={`scope-button${active ? ' is-active' : ''}`}
                  aria-pressed={active}
                  onClick={() => onScopeChange(option.id)}
                >
                  {active ? <Icon name="check" size={13} /> : null}
                  <span>{option.label}</span>
                  <span className="scope-button__observables">{option.observables.join(' + ')}</span>
                </button>
              );
            })}
          </div>
          {activeScope?.note ? <p className="scope-note">{activeScope.note}</p> : null}
        </>
      ) : (
        <p className="scope-note">Observables in scope: {comparison.observables.join(', ') || 'none'}.</p>
      )}

      <p className="scope-note">Input bounds: {Object.entries(comparison.domains).map(([name, domain]) =>
        `${name}: ${formatDomainDisplay(specification.inputs[name], domain)}`).join(' · ') || 'none'}.</p>
      <div className="class-list" aria-label="Equivalence classes">
        {comparison.classes.map((group, index) => (
          <div key={group.representative_id} className="class-row">
            <span className="class-label">Class {index + 1}</span>
            {group.member_ids.map(id => {
                const selected = selectedId === id;
              return onSelectInterpretation ? (
                <button
                  key={id}
                  type="button"
                  className={`class-chip class-chip--button${selected ? ' is-selected' : ''}`}
                  aria-pressed={selected}
                  aria-label={`Select interpretation ${id}: ${nameFor(id)}`}
                  title={`Interpretation ${id}`}
                  onClick={() => onSelectInterpretation(id)}
                >
                  {selected ? <Icon name="check" size={13} /> : null} {nameFor(id)}
                </button>
              ) : (
                <span key={id} className="class-chip" title={`Interpretation ${id}`}>{nameFor(id)}</span>
              );
            })}
            {group.member_ids.length > 1 ? (
              <span className="class-equivalent"><span aria-hidden="true">≡</span> Equivalent group</span>
            ) : (
              <span className="class-single">single member</span>
            )}
          </div>
        ))}
        {!comparison.classes.length ? <p className="empty-note">No equivalence classes were reported.</p> : null}
      </div>
      <p className="scope-note">
        Classes are bounded by the selected observables and input domains. Separate classes alone do not prove divergence.
      </p>

      <div className="pair-list" aria-label="Pairwise comparison results">
        {comparison.pairs.map((pair, index) => {
          const active = Boolean(selectedId && pair.interpretation_ids.includes(selectedId));
          const [left, right] = pair.interpretation_ids;
          return (
            <div key={`${left}-${right}-${index}`} className={`pair-row${active ? ' is-active' : ''}`}>
              <span className="pair-ids">
                {onSelectInterpretation ? (
                  <button type="button" className="pair-id-button" title={`Interpretation ${left}`} onClick={() => onSelectInterpretation(left)}>{nameFor(left)}</button>
                ) : <span>{nameFor(left)}</span>}
                <span aria-hidden="true">↔</span>
                {onSelectInterpretation ? (
                  <button type="button" className="pair-id-button" title={`Interpretation ${right}`} onClick={() => onSelectInterpretation(right)}>{nameFor(right)}</button>
                ) : <span>{nameFor(right)}</span>}
              </span>
              <StatusBadge status={pair.status} timedOut={pair.timed_out} />
              <span className="pair-detail">
                {pair.reason ? <span className="pair-reason">{pair.reason}</span> : null}
                {pair.counterexample_inputs ? (
                  <span>witness: {formatInputs(specification, pair.counterexample_inputs)}</span>
                ) : null}
                {pair.minimization ? (
                  <span>
                    minimization: {pair.minimization.outcome}
                    {pair.minimization.minimality_proven ? ' · proven' : ''}
                  </span>
                ) : null}
                {pair.status === 'EQUIVALENT_WITHIN_DOMAIN' ? <span>no disagreement within domain</span> : null}
                <span className="pair-elapsed">solver {formatElapsed(pair.solver_elapsed_ms)}</span>
              </span>
            </div>
          );
        })}
        {!comparison.pairs.length ? <p className="empty-note">No pair comparisons were reported.</p> : null}
      </div>

      {comparison.unresolved_pairs.length ? (
        <div className="unresolved-note">
          <span aria-hidden="true">?</span>
          <span>
            Unresolved pairs: {comparison.unresolved_pairs.map(([left, right]) => `${left} ↔ ${right}`).join(', ')}.
            No divergence or equivalence is claimed for these pairs.
          </span>
        </div>
      ) : null}

      {stateSamples?.length ? (
        <div className="state-samples" aria-label="Additional pair outcome states">
          <div className="state-samples__head">
            <span className="state-samples__title">Other pair outcomes</span>
            <span className="state-samples__note">Static UI samples — not live analysis</span>
          </div>
          {stateSamples.map(sample => (
            <div key={sample.id} className="state-sample">
              <StatusBadge status={sample.status} timedOut={sample.timed_out} />
              <span className="state-sample__reason">{sample.reason}</span>
              <span className="state-sample__desc">{sample.description}</span>
            </div>
          ))}
        </div>
      ) : null}
    </section>
  );
}
