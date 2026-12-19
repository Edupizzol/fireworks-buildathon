import { useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import type { Witness } from '../exploration/api.ts';
import type { Provenance, Specification, Value } from '../exploration/csl.ts';
import {
  analyzeDivergence, describeLocation, isOutputRoot, nodeAtPath, operationLabel, stepEvidence,
  type AlignedRow, type DivergenceAnalysis, type SideStep, type WitnessChoice, type WitnessVersion,
} from '../prototype/divergence.ts';
import {
  booleanLabel, fieldLabel, formatDisplayValueWithUnit, formatExpression, formatFieldValue, inputValue, sameValue,
} from '../prototype/format.ts';
import { evidenceIndexMap } from '../prototype/source.ts';
import { accentStyle } from '../prototype/theme.ts';
import type { ExamplePresentation } from '../prototype/types.ts';
import { Icon } from './Icon.tsx';

type Props = {
  specification: Specification;
  choices: readonly WitnessChoice[];
  presentation?: ExamplePresentation;
  provenance?: Provenance;
  selectedEvidenceId?: string | null;
  onSelectEvidence?: (id: string) => void;
  /** Controlled pair selection (index into `choices`). Uncontrolled when omitted. */
  pairIndex?: number;
  onPairChange?: (index: number) => void;
  /** Hide the pair picker when another control on the page already selects the pair. */
  showPairPicker?: boolean;
  version?: WitnessVersion;
  onVersionChange?: (version: WitnessVersion) => void;
  /** Explains how this witness relates to the rest of the page. */
  hint?: string;
};

type Side = 'left' | 'right';

export function DivergenceExplorer({
  specification, choices, presentation, provenance, selectedEvidenceId, onSelectEvidence,
  pairIndex, onPairChange, showPairPicker = true, version, onVersionChange,
  hint = 'One verified input, replayed step by step through both readings.',
}: Props) {
  const headingId = useId();
  const pairSelectId = useId();
  const [localPair, setLocalPair] = useState(0);
  const [localVersion, setLocalVersion] = useState<WitnessVersion>('original');
  const index = Math.min(pairIndex ?? localPair, Math.max(choices.length - 1, 0));
  const choice = choices[index];
  const requested = version ?? localVersion;
  const active: WitnessVersion = requested === 'minimized' && choice?.minimized ? 'minimized' : 'original';
  if (!choice) return null;
  const witness = active === 'minimized' && choice.minimized ? choice.minimized : choice.original;
  const setPair = (next: number) => { setLocalPair(next); onPairChange?.(next); };
  const setVersion = (next: WitnessVersion) => { setLocalVersion(next); onVersionChange?.(next); };
  const names = choice.pair.interpretation_ids.map(id => interpretationName(id, presentation));

  return (
    <section className="section divergence" aria-labelledby={headingId} data-witness={active}>
      <div className="section-heading">
        <h2 id={headingId}>Where the readings split</h2>
        <p className="section-hint">{hint}</p>
      </div>
      <div className="divergence-card">
        <div className="divergence-controls">
          {showPairPicker && choices.length > 1 ? (
            <div className="divergence-field">
              <label htmlFor={pairSelectId}>Compare</label>
              <select id={pairSelectId} value={index} onChange={event => setPair(Number(event.target.value))}>
                {choices.map((item, i) => (
                  <option key={item.pair.interpretation_ids.join('~')} value={i}>
                    {item.pair.interpretation_ids.map(id => interpretationName(id, presentation)).join(' vs ')}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <p className="divergence-pair">
              <span className="id-dot" style={accentStyle(interpretationIndex(specification, choice.pair.interpretation_ids[0]))} aria-hidden="true" />
              {names[0]}
              <span className="divergence-pair__vs">vs</span>
              <span className="id-dot" style={accentStyle(interpretationIndex(specification, choice.pair.interpretation_ids[1]))} aria-hidden="true" />
              {names[1]}
            </p>
          )}
          <WitnessSwitch choice={choice} active={active} onChange={setVersion} />
        </div>
        <ExplorerBody
          key={`${choice.pair.interpretation_ids.join('~')}:${active}`}
          specification={specification}
          witness={witness}
          comparedTo={active === 'minimized' ? choice.original : undefined}
          names={names as [string, string]}
          presentation={presentation}
          provenance={provenance}
          selectedEvidenceId={selectedEvidenceId}
          onSelectEvidence={onSelectEvidence}
        />
      </div>
    </section>
  );
}

function WitnessSwitch({ choice, active, onChange }: {
  choice: WitnessChoice; active: WitnessVersion; onChange: (version: WitnessVersion) => void;
}) {
  if (!choice.minimized) {
    return <p className="divergence-note">Original witness · no minimized witness was reported for this pair.</p>;
  }
  const minimizedLabel = choice.minimalityProven ? 'Proven minimum' : 'Reduced (not proven minimal)';
  return (
    <div className="witness-switch" role="group" aria-label="Witness version">
      <button type="button" className="witness-switch__option" aria-pressed={active === 'original'} onClick={() => onChange('original')}>
        Original witness
      </button>
      <button type="button" className="witness-switch__option" aria-pressed={active === 'minimized'} onClick={() => onChange('minimized')}
        title={choice.minimalityProven
          ? 'Smallest disagreeing input under the solver ranking, proven minimal and replayed by the reference interpreter.'
          : 'A smaller disagreeing input, replayed by the reference interpreter; minimality was not proven.'}>
        <Icon name="arrowDown" size={14} /> {minimizedLabel}
      </button>
    </div>
  );
}

function ExplorerBody({
  specification, witness, comparedTo, names, presentation, provenance, selectedEvidenceId, onSelectEvidence,
}: {
  specification: Specification; witness: Witness; comparedTo?: Witness; names: [string, string];
  presentation?: ExamplePresentation; provenance?: Provenance;
  selectedEvidenceId?: string | null; onSelectEvidence?: (id: string) => void;
}) {
  const analysis = useMemo(() => analyzeDivergence(specification, witness), [specification, witness]);
  const [scope, setScope] = useState<'relevant' | 'all'>('relevant');
  const visible = useMemo(
    () => analysis.rows.map((row, rowIndex) => ({ row, rowIndex })).filter(({ row }) => scope === 'all' || row.relevant),
    [analysis, scope],
  );
  const [current, setCurrent] = useState<number>(analysis.firstDivergence ?? analysis.rows.length - 1);
  const position = Math.max(0, visible.findIndex(item => item.rowIndex === current));
  const currentRow = analysis.rows[visible[position]?.rowIndex ?? current];

  return (
    <>
      <SharedInputs specification={specification} witness={witness} comparedTo={comparedTo} presentation={presentation} />
      <Outcomes specification={specification} witness={witness} names={names} presentation={presentation} />
      <FirstSplit specification={specification} analysis={analysis} witness={witness} names={names} presentation={presentation}
        selectedEvidenceId={selectedEvidenceId} onSelectEvidence={onSelectEvidence}
        onShow={() => { if (analysis.firstDivergence !== null) setCurrent(analysis.firstDivergence); }} />
      <div className="trace-sync">
        <div className="trace-sync__bar">
          <h3 className="trace-sync__title">Step through both readings</h3>
          <div className="witness-switch witness-switch--small" role="group" aria-label="Steps shown">
            <button type="button" className="witness-switch__option" aria-pressed={scope === 'relevant'} onClick={() => setScope('relevant')}>
              Steps behind the difference
            </button>
            <button type="button" className="witness-switch__option" aria-pressed={scope === 'all'} onClick={() => setScope('all')}>
              All steps ({analysis.rows.length})
            </button>
          </div>
        </div>
        <Stepper count={visible.length} position={position}
          onMove={next => setCurrent(visible[Math.max(0, Math.min(visible.length - 1, next))].rowIndex)}
          onFirstDifference={analysis.firstDivergence !== null && visible.some(item => item.rowIndex === analysis.firstDivergence)
            ? () => setCurrent(analysis.firstDivergence!) : undefined} />
        {currentRow ? (
          <StepInspector specification={specification} row={currentRow} witness={witness} names={names}
            isFirst={visible[position]?.rowIndex === analysis.firstDivergence} presentation={presentation} provenance={provenance}
            selectedEvidenceId={selectedEvidenceId} onSelectEvidence={onSelectEvidence} />
        ) : null}
        <AlignedSteps specification={specification} rows={visible} witness={witness} names={names}
          current={visible[position]?.rowIndex ?? -1} first={analysis.firstDivergence} presentation={presentation}
          onSelect={setCurrent} />
      </div>
    </>
  );
}

function SharedInputs({ specification, witness, comparedTo, presentation }: {
  specification: Specification; witness: Witness; comparedTo?: Witness; presentation?: ExamplePresentation;
}) {
  return (
    <div className="divergence-inputs">
      <span className="divergence-label">Same input for both</span>
      <div className="input-row" aria-label="Shared witness inputs">
        {Object.entries(specification.inputs).map(([name, declaration]) => {
          const value = witness.inputs[name];
          const before = comparedTo?.inputs[name];
          const changed = comparedTo !== undefined && before !== value;
          return (
            <span key={name} className={`input-chip${changed ? ' is-changed' : ''}`}>
              <span className="input-chip__name">{fieldLabel(presentation, 'inputs', name)}</span>
              <span className="input-chip__value">
                {value === undefined ? '—' : formatFieldValue(inputValue(declaration, value), presentation, 'inputs', name)}
              </span>
              {changed && before !== undefined ? (
                <span className="input-chip__was">was {formatFieldValue(inputValue(declaration, before), presentation, 'inputs', name)}</span>
              ) : null}
            </span>
          );
        })}
        <span className="verify-flag" title="Replayed by the reference interpreter and confirmed by the solver.">
          <Icon name="check" size={14} /> Verified
        </span>
      </div>
    </div>
  );
}

function Outcomes({ specification, witness, names, presentation }: {
  specification: Specification; witness: Witness; names: [string, string]; presentation?: ExamplePresentation;
}) {
  const differing = witness.differing_observables;
  const outputs = [...differing, ...Object.keys(specification.outputs).filter(name => !differing.includes(name))];
  return (
    <div className="divergence-sides">
      {witness.evaluations.map((evaluation, side) => {
        const interpretation = specification.interpretations.find(item => item.id === evaluation.interpretation_id);
        const rule = presentation?.interpretationLabels[evaluation.interpretation_id]?.rule;
        const other = witness.evaluations[side === 0 ? 1 : 0];
        return (
          <article key={evaluation.interpretation_id} className="divergence-side"
            style={accentStyle(interpretationIndex(specification, evaluation.interpretation_id))}
            aria-label={`${names[side]} outcome`}>
            <h3 className="divergence-side__name"><span className="id-dot" aria-hidden="true" /><span>{names[side]}</span></h3>
            {rule ? <p className="divergence-side__rule">{rule}</p> : interpretation ? (
              <p className="divergence-side__rule">{Object.entries(interpretation.decisions).map(([key, option]) => `${key}: ${option}`).join(' · ')}</p>
            ) : null}
            <dl className="divergence-outputs">
              {outputs.map(name => {
                const value = evaluation.outputs[name];
                const otherValue = other.outputs[name];
                const differs = differing.includes(name);
                const differsHere = value && otherValue && !sameValue(value, otherValue);
                return (
                  <div key={name} className={`divergence-output${differs ? ' is-compared-different' : ''}${!differs && !specification.observables.includes(name) ? ' is-internal' : ''}`}>
                    <dt>{fieldLabel(presentation, 'outputs', name)}{differs ? <span className="sr-only"> (differs)</span> : null}</dt>
                    <dd className={value?.kind === 'bool' ? `tone-${booleanLabel(presentation, 'outputs', name, value.value)?.tone ?? 'neutral'}` : undefined}>
                      {value ? formatFieldValue(value, presentation, 'outputs', name) : '—'}
                      {!differs && differsHere ? <span className="divergence-output__flag">differs · not compared</span> : null}
                    </dd>
                  </div>
                );
              })}
            </dl>
            <p className="divergence-side__steps">{evaluation.trace.length} evaluated steps</p>
          </article>
        );
      })}
    </div>
  );
}

function FirstSplit({
  specification, analysis, witness, names, presentation, selectedEvidenceId, onSelectEvidence, onShow,
}: {
  specification: Specification; analysis: DivergenceAnalysis; witness: Witness; names: [string, string];
  presentation?: ExamplePresentation; selectedEvidenceId?: string | null; onSelectEvidence?: (id: string) => void; onShow: () => void;
}) {
  const titleId = useId();
  const row = analysis.firstDivergence === null ? undefined : analysis.rows[analysis.firstDivergence];
  const evidenceIds = [...new Set(analysis.decisions.flatMap(item => item.evidenceIds))];
  const differing = analysis.differing.map(name => fieldLabel(presentation, 'outputs', name)).join(', ');
  if (!row) {
    return (
      <div className="first-split first-split--none">
        <p>The two readings produce the same compared outputs at this input, so there is no split to show.</p>
      </div>
    );
  }
  const location = rowLocation(specification, row, presentation);
  return (
    <section className="first-split" aria-labelledby={titleId}>
      <div className="first-split__head">
        <span className="first-split__mark"><Icon name="split" size={16} /></span>
        <h3 id={titleId}>First difference: {location}</h3>
        <button type="button" className="case-button" onClick={onShow}>Show this step</button>
      </div>
      <p className="first-split__lead">
        {analysis.agreedBefore > 0
          ? `Both readings agree on ${analysis.agreedBefore} earlier step${analysis.agreedBefore === 1 ? '' : 's'} behind ${differing}. Then they diverge here:`
          : `The readings diverge at their first step behind ${differing}:`}
      </p>
      <div className="first-split__values">
        {(['left', 'right'] as const).map((side, i) => {
          const entry = row[side];
          return (
            <div key={side} className="first-split__value"
              style={accentStyle(interpretationIndex(specification, witness.evaluations[i].interpretation_id))}>
              <span className="first-split__who"><span className="id-dot" aria-hidden="true" /><span>{names[i]}</span></span>
              {entry ? (
                <>
                  <strong>{stepValue(entry, presentation)}</strong>
                  <span className="first-split__how">{operationLabel(entry.step.op)}{entry.step.reference ? ` “${entry.step.reference}”` : ''}</span>
                </>
              ) : <span className="first-split__how">Does not evaluate this step</span>}
            </div>
          );
        })}
      </div>
      {analysis.decisions.length ? (
        <div className="first-split__decision">
          <p>
            The readings choose differently on {analysis.decisions.map((item, i) => (
              <span key={item.ambiguityId}>
                {i > 0 ? (i === analysis.decisions.length - 1 ? ' and ' : ', ') : ''}
                <strong>{presentation?.ambiguityLabels[item.ambiguityId] ?? item.ambiguityId}</strong>
                {' '}({optionLabel(item.ambiguityId, item.left, presentation)} vs {optionLabel(item.ambiguityId, item.right, presentation)})
              </span>
            ))}. That choice rests on this wording:
          </p>
          <EvidenceQuotes specification={specification} ids={evidenceIds} selectedEvidenceId={selectedEvidenceId} onSelectEvidence={onSelectEvidence} />
        </div>
      ) : null}
    </section>
  );
}

function EvidenceQuotes({ specification, ids, selectedEvidenceId, onSelectEvidence }: {
  specification: Specification; ids: readonly string[]; selectedEvidenceId?: string | null; onSelectEvidence?: (id: string) => void;
}) {
  const indexes = evidenceIndexMap(specification.source_evidence);
  const items = ids.flatMap(id => {
    const item = specification.source_evidence.find(evidence => evidence.id === id);
    return item ? [item] : [];
  });
  if (!items.length) return null;
  return (
    <ul className="evidence-quotes">
      {items.map(item => {
        const content = (
          <>
            <span className="evidence-quotes__index">[{indexes.get(item.id)}]</span>
            <span className="evidence-quotes__text">“{item.quote}”</span>
          </>
        );
        return (
          <li key={item.id}>
            {onSelectEvidence ? (
              <button type="button" className={`evidence-quotes__button${selectedEvidenceId === item.id ? ' is-selected' : ''}`}
                aria-pressed={selectedEvidenceId === item.id} onClick={() => onSelectEvidence(item.id)}
                title="Highlight this wording in the requirement">
                {content}
              </button>
            ) : <span className="evidence-quotes__button">{content}</span>}
          </li>
        );
      })}
    </ul>
  );
}

function Stepper({ count, position, onMove, onFirstDifference }: {
  count: number; position: number; onMove: (next: number) => void; onFirstDifference?: () => void;
}) {
  return (
    <div className="stepper" role="group" aria-label="Trace navigation">
      <button type="button" className="case-button" onClick={() => onMove(position - 1)} disabled={position <= 0}>
        <Icon name="chevron" size={14} style={{ transform: 'rotate(180deg)' }} /> Previous step
      </button>
      <span className="stepper__position" aria-live="polite">Step {count ? position + 1 : 0} of {count}</span>
      <button type="button" className="case-button" onClick={() => onMove(position + 1)} disabled={position >= count - 1}>
        Next step <Icon name="chevron" size={14} />
      </button>
      {onFirstDifference ? (
        <button type="button" className="case-button stepper__jump" onClick={onFirstDifference}>
          <Icon name="split" size={14} /> Jump to first difference
        </button>
      ) : null}
    </div>
  );
}

function StepInspector({
  specification, row, witness, names, isFirst, presentation, provenance, selectedEvidenceId, onSelectEvidence,
}: {
  specification: Specification; row: AlignedRow; witness: Witness; names: [string, string]; isFirst: boolean;
  presentation?: ExamplePresentation; provenance?: Provenance; selectedEvidenceId?: string | null; onSelectEvidence?: (id: string) => void;
}) {
  return (
    <div className={`step-inspector step-inspector--${row.status}${isFirst ? ' is-first' : ''}`} aria-label="Selected step">
      <p className="step-inspector__verdict">
        <StatusMark status={row.status} />
        <span>{statusText(row.status, names)}{isFirst ? ' · first difference' : ''}</span>
      </p>
      <div className="step-inspector__sides">
        {(['left', 'right'] as const).map((side, i) => {
          const entry = row[side];
          const evaluation = witness.evaluations[i];
          const node = entry ? nodeAtPath(specification, entry.step.path) : undefined;
          const evidence = entry ? stepEvidence(specification, provenance, entry.step.path, evaluation.interpretation_id) : [];
          return (
            <div key={side} className="step-side" style={accentStyle(interpretationIndex(specification, evaluation.interpretation_id))}>
              <span className="step-side__who"><span className="id-dot" aria-hidden="true" /><span>{names[i]}</span></span>
              {entry ? (
                <>
                  <span className="step-side__value">{stepValue(entry, presentation)}</span>
                  <span className="step-side__where">{locationText(specification, entry.step.path, presentation)}</span>
                  <span className="step-side__meta">
                    Step {entry.index + 1} of {evaluation.trace.length} · {operationLabel(entry.step.op)}
                    {entry.step.selected ? ` · took the “${entry.step.selected === 'then_expr' ? 'if true' : 'if false'}” branch` : ''}
                    {entry.step.reference ? ` · “${entry.step.reference}” ${entry.step.cached ? '(reused)' : '(computed)'}` : ''}
                    {entry.step.short_circuit ? ' · short-circuited' : ''}
                  </span>
                  {node ? <code className="step-side__formula">{formatExpression(node)}</code> : null}
                  {evidence.length ? (
                    <EvidenceQuotes specification={specification} ids={evidence} selectedEvidenceId={selectedEvidenceId} onSelectEvidence={onSelectEvidence} />
                  ) : null}
                </>
              ) : <span className="step-side__absent">This reading does not evaluate this step.</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function AlignedSteps({ specification, rows, witness, names, current, first, presentation, onSelect }: {
  specification: Specification; rows: readonly { row: AlignedRow; rowIndex: number }[]; witness: Witness; names: [string, string];
  current: number; first: number | null; presentation?: ExamplePresentation; onSelect: (rowIndex: number) => void;
}) {
  const listId = useId();
  const listRef = useRef<HTMLOListElement>(null);
  const position = rows.findIndex(item => item.rowIndex === current);
  const move = (next: number) => {
    const target = rows[Math.max(0, Math.min(rows.length - 1, next))];
    if (!target) return;
    onSelect(target.rowIndex);
    listRef.current?.querySelector(`#${CSS.escape(`${listId}-${target.rowIndex}`)}`)?.scrollIntoView({ block: 'nearest' });
  };
  const onKeyDown = (event: KeyboardEvent<HTMLOListElement>) => {
    const keys: Record<string, number> = { ArrowDown: position + 1, ArrowUp: position - 1, Home: 0, End: rows.length - 1 };
    if (!(event.key in keys)) return;
    event.preventDefault();
    move(keys[event.key]);
  };
  return (
    <div className="aligned-steps">
      <div className="aligned-steps__head" aria-hidden="true">
        {witness.evaluations.map((evaluation, i) => (
          <span key={evaluation.interpretation_id} style={accentStyle(interpretationIndex(specification, evaluation.interpretation_id))}>
            <span className="id-dot" /><span>{names[i]}</span>
          </span>
        ))}
      </div>
      <ol ref={listRef} className="aligned-steps__list" role="listbox" tabIndex={0} aria-label="Aligned execution steps. Use arrow keys to move."
        aria-activedescendant={position >= 0 ? `${listId}-${current}` : undefined} onKeyDown={onKeyDown}>
        {rows.map(({ row, rowIndex }) => (
          <li key={row.key + rowIndex} id={`${listId}-${rowIndex}`} role="option" aria-selected={rowIndex === current}
            className={`aligned-step aligned-step--${row.status}${rowIndex === current ? ' is-current' : ''}${rowIndex === first ? ' is-first' : ''}`}
            onClick={() => onSelect(rowIndex)}>
            <span className="aligned-step__where">
              <StatusMark status={row.status} />
              <span>{rowLocation(specification, row, presentation)}</span>
              {rowIndex === first ? <span className="aligned-step__badge">First difference</span> : null}
              <span className="sr-only">, {statusText(row.status, names)}</span>
            </span>
            <StepCell entry={row.left} presentation={presentation} />
            <StepCell entry={row.right} presentation={presentation} />
          </li>
        ))}
      </ol>
    </div>
  );
}

function StepCell({ entry, presentation }: { entry?: SideStep; presentation?: ExamplePresentation }) {
  if (!entry) return <span className="aligned-step__cell is-absent">not evaluated</span>;
  return (
    <span className="aligned-step__cell">
      <span className="aligned-step__value">{stepValue(entry, presentation)}</span>
      <span className="aligned-step__op">{entry.index + 1}. {operationLabel(entry.step.op)}</span>
    </span>
  );
}

function StatusMark({ status }: { status: AlignedRow['status'] }) {
  const icon = status === 'same' ? 'equal' : status === 'value' ? 'notEqual' : status === 'operation' ? 'info' : 'split';
  return <span className={`status-mark status-mark--${status}`}><Icon name={icon} size={13} /></span>;
}

function statusText(status: AlignedRow['status'], names: [string, string]): string {
  switch (status) {
    case 'same': return 'Same step, same value';
    case 'value': return 'Different values';
    case 'operation': return 'Different operation, same value';
    case 'left-only': return `Only ${names[0]} evaluates this`;
    case 'right-only': return `Only ${names[1]} evaluates this`;
  }
}

function stepValue(entry: SideStep, presentation?: ExamplePresentation): string {
  const output = isOutputRoot(entry.step.path);
  return output ? formatFieldValue(entry.step.result, presentation, 'outputs', output) : formatStep(entry.step.result, presentation);
}

function formatStep(value: Value, presentation?: ExamplePresentation): string {
  return formatDisplayValueWithUnit(value, presentation);
}

function locationText(specification: Specification, path: string, presentation?: ExamplePresentation): string {
  const location = describeLocation(specification, path, presentation);
  return [location.owner, ...location.detail].join(' › ');
}

function rowLocation(specification: Specification, row: AlignedRow, presentation?: ExamplePresentation): string {
  const left = row.left ? describeLocation(specification, row.left.step.path, presentation) : undefined;
  const right = row.right ? describeLocation(specification, row.right.step.path, presentation) : undefined;
  if (left && right) {
    const owner = left.owner === right.owner ? left.owner : `${left.owner} / ${right.owner}`;
    if (left.detail.join() === right.detail.join()) return [owner, ...left.detail].join(' › ');
    return `${[left.owner, ...left.detail].join(' › ')} / ${[right.owner, ...right.detail].join(' › ')}`;
  }
  const only = left ?? right;
  return only ? [only.owner, ...only.detail].join(' › ') : row.key;
}

function interpretationName(id: string, presentation?: ExamplePresentation): string {
  return presentation?.interpretationLabels[id]?.name ?? id;
}

function interpretationIndex(specification: Specification, id: string): number {
  return Math.max(0, specification.interpretations.findIndex(item => item.id === id));
}

function optionLabel(ambiguityId: string, option: string, presentation?: ExamplePresentation): string {
  return presentation?.optionLabels[`${ambiguityId}.${option}`] ?? option;
}
