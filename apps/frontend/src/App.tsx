import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { AppHeader } from './components/AppHeader.tsx';
import { AssumptionsPanel } from './components/AssumptionsPanel.tsx';
import { BranchExplorer } from './components/BranchExplorer.tsx';
import { ComparisonPanel } from './components/ComparisonPanel.tsx';
import { Disclosure } from './components/Disclosure.tsx';
import { DivergenceExplorer } from './components/DivergenceExplorer.tsx';
import { EvidencePanel } from './components/EvidencePanel.tsx';
import { ExecutionTrace } from './components/ExecutionTrace.tsx';
import { RequestNotice, TypedInputs, type ExplorationActions } from './components/ExplorationControls.tsx';
import { Icon } from './components/Icon.tsx';
import { InterpretationCards } from './components/InterpretationCards.tsx';
import { ObservableResults } from './components/ObservableResults.tsx';
import { RequirementText } from './components/RequirementText.tsx';
import { VerifiedWitnesses } from './components/VerifiedWitnesses.tsx';
import { modeLabel, type AnalyzeResponse } from './exploration/api.ts';
import { presets } from './exploration/presets.ts';
import type { ExplorationState } from './exploration/state.ts';
import { useExploration } from './exploration/useExploration.ts';
import { useBackendHealth } from './health.ts';
import { ImpactPanel } from './impact/ImpactPanel.tsx';
import { toComparisonView } from './prototype/comparison.ts';
import { witnessChoices, type WitnessVersion } from './prototype/divergence.ts';
import { derivePresentation } from './prototype/presentation.ts';
import type { ExamplePresentation } from './prototype/types.ts';

// Loaded on demand so committed fixtures never ship in the main bundle.
const OpeningPreview = lazy(() => import('./components/OpeningPreview.tsx'));

export function App() {
  const health = useBackendHealth();
  const { state, actions } = useExploration({ initialText: presets[0].text });
  const result = state.analysis.status === 'ready' ? state.analysis.result : null;
  const presentation = useMemo(() => (result ? derivePresentation(result.specification) : undefined), [result]);
  // Witness and evidence selection are shared by the hero, the divergence explorer and the requirement text.
  // They are tied to the analysis they were made for, so a new analysis starts from the defaults.
  const [selection, setSelection] = useState<{ result: AnalyzeResponse | null; pair: number; version: WitnessVersion; evidence: string | null }>(
    { result: null, pair: 0, version: 'original', evidence: null });
  const current = selection.result === result ? selection : { result, pair: 0, version: 'original' as WitnessVersion, evidence: null };
  const update = (patch: Partial<Omit<typeof current, 'result'>>) => setSelection({ ...current, ...patch });
  const toggleEvidence = (id: string) => update({ evidence: current.evidence === id ? null : id });
  const choices = result ? witnessChoices(result.comparison) : [];
  const loading = state.analysis.status === 'loading';
  const missingFacts = state.analysis.status === 'error' && state.analysis.error.error === 'missing_facts';
  const single = result ? isSingleReading(result) : false;
  useEffect(() => { if (result) revealResult(); }, [result]);
  return (
    <div className="app">
      <a className="skip-link" href="#requirement">Skip to requirement</a>
      <AppHeader health={health} mode={result?.mode} />
      <main className="page">
        <section className="workbench" aria-labelledby="requirement-heading">
          <form className="requirement-editor" onSubmit={event => { event.preventDefault(); actions.analyze(); }}>
            <div className="workbench__head">
              <h2 id="requirement-heading" className="requirement__label"><label htmlFor="requirement">Requirement</label></h2>
              <p className="workbench__lede">Paste a rule. CounterSpec finds readings that disagree and proves it with one concrete input.</p>
            </div>
            <textarea id="requirement" rows={3} value={state.text} aria-describedby="requirement-help"
              onChange={event => actions.setText(event.target.value)} />
            <div className="workbench__actions">
              <div className="preset-buttons" role="group" aria-labelledby="preset-label">
                <span id="preset-label" className="preset-buttons__label">Examples</span>
                {presets.map(preset => (
                  <button type="button" className="case-button" key={preset.id} aria-pressed={preset.text === state.text}
                    onClick={() => actions.setText(preset.text)}>{preset.label}</button>
                ))}
                <a className="text-link" href="?view=fixtures">Offline worked examples</a>
              </div>
              <label className="language-toggle">
                <input type="checkbox" checked={state.language === 'pt-BR'}
                  onChange={event => actions.setLanguage(event.target.checked ? 'pt-BR' : 'en')} />
                Português (experimental)
              </label>
              <button className="button-primary" type="submit" disabled={!state.text.trim() || loading}>Analyze requirement</button>
            </div>
            <p id="requirement-help" className="sr-only">Examples load text only. Analysis runs only when you submit.</p>
          </form>
          <RequestNotice request={state.analysis} operation="Analysis" onRetry={() => actions.retry('analysis')}
            onEditRequirement={focusRequirement} />
          {result ? (
            <div className={`workbench__source${single ? ' workbench__source--single' : ''}`}>
              <p className="workbench__source-label">{modeLabel(result.mode)} · {single ? 'wording behind the reading' : 'wording behind each ambiguity'}</p>
              <RequirementText source={result.specification.source} evidence={result.specification.source_evidence}
                ambiguities={result.specification.ambiguities} selectedEvidenceId={current.evidence}
                onSelectEvidence={toggleEvidence} presentation={presentation} />
            </div>
          ) : null}
        </section>
        {result && presentation ? (
          <>
            {result.limitations.length ? (
              <ul className="notice-list" aria-label="Analysis limitations">
                {result.limitations.map((note, i) => <li key={i}>{note}</li>)}
              </ul>
            ) : null}
            {single ? <SingleReading result={result} presentation={presentation} /> : (
              <VerifiedWitnesses specification={result.specification} comparison={result.comparison} onLoad={actions.loadInputs}
                pairIndex={current.pair} onPairChange={pair => update({ pair })} version={current.version} presentation={presentation} />
            )}
            <NextSteps result={result} />
            {choices.length ? (
              <DivergenceExplorer specification={result.specification} choices={choices} provenance={result.provenance}
                pairIndex={current.pair} onPairChange={pair => update({ pair })} showPairPicker={false}
                version={current.version} onVersionChange={version => update({ version })} presentation={presentation}
                hint="The solver witness shown above, replayed step by step through both readings."
                selectedEvidenceId={current.evidence} onSelectEvidence={toggleEvidence} />
            ) : null}
            <AnalysisDetails result={result} state={state} actions={actions} presentation={presentation}
              selectedEvidence={current.evidence} onSelectEvidence={toggleEvidence} />
          </>
        ) : missingFacts ? null : (
          // After a missing-facts response the next step is editing; the worked example stays one link away.
          <Suspense fallback={null}>
            <OpeningPreview text={state.text} />
          </Suspense>
        )}
      </main>
      <footer className="app-footer"><p>CSL v1 · Interpretations are never chosen automatically.</p></footer>
    </div>
  );
}

/**
 * Move focus to the result heading once an analysis returns, so keyboard and screen-reader users land on it.
 * Scrolls (instantly) only when the result block does not fit in the viewport, as on mobile.
 */
function revealResult() {
  const heading = document.querySelector<HTMLElement>('.witnesses .disagreement__question, #single-reading-title');
  if (!heading) return;
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
  const block = heading.closest('.disagreement, .single-reading') ?? heading;
  if (block.getBoundingClientRect().bottom > window.innerHeight) heading.scrollIntoView({ block: 'start' });
}

function focusRequirement() {
  const field = document.getElementById('requirement');
  if (!(field instanceof HTMLTextAreaElement)) return;
  field.focus({ preventScroll: true });
  field.scrollIntoView({ block: 'center' });
  field.setSelectionRange(field.value.length, field.value.length);
}

/** Exactly one extracted reading and nothing to compare: a different state from equivalence or an inconclusive comparison. */
function isSingleReading(result: AnalyzeResponse) {
  return result.specification.interpretations.length === 1 && result.comparison.pairs.length === 0 &&
    result.comparison.unresolved_pairs.length === 0;
}

function SingleReading({ result, presentation }: { result: AnalyzeResponse; presentation: ExamplePresentation }) {
  const [only] = result.specification.interpretations;
  const label = presentation.interpretationLabels[only.id];
  return (
    <section className="panel card single-reading" aria-labelledby="single-reading-title">
      <div className="card__heading">
        <h2 id="single-reading-title">One interpretation found</h2>
        <p className="section-hint">{modeLabel(result.mode)} · no comparison was run</p>
      </div>
      <p>
        The extraction produced a single reading of this requirement, so there was no competing reading to compare
        and no solver witness to show. This does not prove the requirement is unambiguous, complete or correct:
        it only means this analysis found one reading.
      </p>
      <p className="single-reading__name">
        <span>Reading</span> <strong title={`Interpretation ID: ${only.id}`}>{label?.name ?? 'Interpretation 1'}</strong>
      </p>
      <p className="card__status">Inspect it below, try your own inputs with it, then clarify and export acceptance tests if it matches your intent.</p>
    </section>
  );
}

/** In-page shortcuts to the follow-up actions, so they are discoverable without scrolling blind. */
function NextSteps({ result }: { result: AnalyzeResponse }) {
  return (
    <nav className="next-steps" aria-label="Next steps">
      <span className="next-steps__label">Next</span>
      <a className="text-link" href="#clarification-title">Clarify intent</a>
      {result.specification.interpretations.length >= 2 ? <a className="text-link" href="#impact-title">Simulate impact</a> : null}
      <a className="text-link" href="#evaluate-title">Try your own inputs</a>
      <a className="text-link" href="#export-title"><Icon name="download" size={14} /> Acceptance tests</a>
    </nav>
  );
}

function AnalysisDetails({ result, state, actions, presentation, selectedEvidence, onSelectEvidence }: {
  result: AnalyzeResponse; state: ExplorationState; actions: ExplorationActions; presentation: ExamplePresentation;
  selectedEvidence: string | null; onSelectEvidence: (id: string) => void;
}) {
  const spec = result.specification;
  const comparison = toComparisonView(result.comparison);
  const viableIds = state.acceptedClarification?.clarification.viable_ids;
  const interpretation = spec.interpretations.find(item => item.id === state.selectedId) ?? null;
  const interpretationName = interpretation ? presentation.interpretationLabels[interpretation.id]?.name ?? interpretation.id : null;
  const evaluated = state.evaluation.status === 'ready' ? state.evaluation.result : null;
  return (
    <>
      <InterpretationCards specification={spec} selectedId={state.selectedId} onSelect={actions.selectCandidate}
        comparison={comparison} viableIds={viableIds} presentation={presentation} />
      <ClarificationPanel result={result} state={state} actions={actions} presentation={presentation} />
      {spec.interpretations.length >= 2 ? <ImpactPanel specification={spec} onLoad={actions.loadInputs} presentation={presentation} /> : null}
      <section className="section card" aria-labelledby="evaluate-title">
        <div className="card__heading">
          <h2 id="evaluate-title">Try concrete inputs</h2>
          <p className="section-hint">Your own inputs, evaluated by one selected interpretation. Independent of the solver witness above.</p>
        </div>
        <TypedInputs specification={spec} state={state} actions={actions} presentation={presentation} />
        <p className="card__status">
          {!interpretationName
            ? 'Select an interpretation under Possible interpretations to evaluate. Using a witness only fills these inputs.'
            : <>Evaluating with <strong>{interpretationName}</strong> <code title="Interpretation ID">{interpretation!.id}</code></>}
        </p>
        <RequestNotice request={state.evaluation} operation="Evaluation" onRetry={() => actions.retry('evaluation')} />
        {evaluated ? (
          <>
            <p className="card__status">{modeLabel(evaluated.mode)} · Concrete evaluation</p>
            {evaluated.limitations.map((note, i) => <p className="card__status" key={i}>{note}</p>)}
            <ObservableResults specification={spec} evaluations={[evaluated.evaluation]} selectedId={state.selectedId}
              observables={evaluated.evaluation.observables} presentation={presentation} />
            <Disclosure title="Execution trace" hint={interpretationName ?? ''}>
              <ExecutionTrace specification={spec} interpretation={interpretation} evaluation={evaluated.evaluation} />
            </Disclosure>
          </>
        ) : null}
      </section>
      <section className="section details" aria-labelledby="details-heading">
        <div className="section-heading">
          <h2 id="details-heading">Technical details</h2>
          <p className="section-hint">Raw CSL names and values, solver evidence and assumptions.</p>
        </div>
        <div className="detail-list">
          <Disclosure title="Solver verification and equivalence" hint={`${comparison.pairs.length} pair comparison${comparison.pairs.length === 1 ? '' : 's'}`}>
            <ComparisonPanel specification={spec} comparison={comparison} presentation={presentation} />
          </Disclosure>
          <Disclosure title="Decision branches" hint={`${spec.ambiguities.length} ambiguit${spec.ambiguities.length === 1 ? 'y' : 'ies'}`}>
            <BranchExplorer specification={spec} selectedId={state.selectedId} onSelect={actions.selectCandidate}
              comparison={comparison} viableIds={viableIds} presentation={presentation} />
          </Disclosure>
          <Disclosure title="Source evidence" hint={`${spec.source_evidence.length} highlighted span${spec.source_evidence.length === 1 ? '' : 's'}`}>
            <EvidencePanel specification={spec} selectedEvidenceId={selectedEvidence} onSelectEvidence={onSelectEvidence}
              presentation={presentation} />
          </Disclosure>
          <Disclosure title="Assumptions" hint={`${spec.assumptions.length} recorded`}>
            <AssumptionsPanel assumptions={spec.assumptions} />
          </Disclosure>
        </div>
      </section>
    </>
  );
}

function ClarificationPanel({ result, state, actions, presentation }: {
  result: AnalyzeResponse; state: ExplorationState; actions: ExplorationActions; presentation: ExamplePresentation;
}) {
  const accepted = state.acceptedClarification;
  const current = accepted?.clarification;
  const pending = state.clarification.status === 'loading';
  const question = current?.status === 'QUESTION' ? current.question : undefined;
  const pair = accepted?.comparison.pairs.find(pair => pair.status === 'DIVERGENT' && question?.witness_pair?.every(
    id => pair.interpretation_ids.includes(id),
  ));
  const name = (id: string) => presentation.interpretationLabels[id]?.name ?? id;
  const names = (ids: readonly string[]) => ids.map(name).join(', ') || 'none';
  return (
    <section className="section card" aria-labelledby="clarification-title">
      <div className="card__heading">
        <h2 id="clarification-title">Clarification</h2>
        <p className="section-hint">Answer one question at a time. Every decision can be undone.</p>
      </div>
      <RequestNotice request={state.clarification} operation="Clarification" onRetry={() => actions.retry('clarification')} />
      {!accepted || !current ? (
        state.clarification.status === 'idle' ? (
          <button className="button-primary" type="button" onClick={actions.startClarification}>Start clarification</button>
        ) : null
      ) : (
        <>
          <p className="card__status">{modeLabel(accepted.mode)} · {current.status === 'RESOLVED' ? 'Resolved behavior' : current.status === 'INCONCLUSIVE' ? 'Inconclusive' : 'Question'}</p>
          <p className="card__status">Remaining: {names(current.viable_ids)}</p>
          {[...accepted.limitations, ...current.limitations].map((note, i) => <p className="card__status" key={i}>{note}</p>)}
          {question ? (
            <div className="clarify-question">
              <p className="clarify-question__prompt">{question.prompt}</p>
              <div className="workbench-actions" role="group" aria-label="Clarification options">
                {question.options.map(option => {
                  const readable = presentation.optionLabels[`${question.ambiguity_id}.${option}`];
                  return <button className="case-button" type="button" key={option} disabled={pending} data-option={option}
                    title={readable && readable !== option ? `Option ID: ${option}` : undefined}
                    onClick={() => actions.answer(option)}>{readable ?? option}</button>;
                })}
              </div>
              {pair ? <Disclosure title="Question witness" hint={pair.interpretation_ids.map(name).join(' vs ')}>
                <VerifiedWitnesses specification={result.specification} comparison={{ ...accepted.comparison, pairs: [pair] }}
                  onLoad={actions.loadInputs} presentation={presentation} />
              </Disclosure> : null}
            </div>
          ) : null}
          <h3 className="card__subheading">Decision history</h3>
          {current.history.length ? (
            <>
              <ol className="decision-history">{current.history.map(({ answer, rationale, eliminated_ids, remaining_ids }, i) => (
                <li key={i}><strong>{presentation.ambiguityLabels[answer.ambiguity_id] ?? answer.ambiguity_id}: {presentation.optionLabels[`${answer.ambiguity_id}.${answer.option_id}`] ?? answer.option_id}</strong> — {rationale}
                  <br /><span className="card__status">Eliminated: {names(eliminated_ids)} · Remaining: {names(remaining_ids)}</span></li>
              ))}</ol>
              <button className="case-button" type="button" disabled={pending} onClick={actions.undo}>
                <Icon name="undo" size={14} /> Undo last decision
              </button>
            </>
          ) : <p className="card__status">No accepted decisions yet.</p>}
        </>
      )}
      <div className="export-block">
        <h3 id="export-title" className="card__subheading">Export acceptance tests</h3>
        {state.clarification.status === 'ready' && current?.status === 'RESOLVED' && current.viable_ids.length > 0 ? (
          current.viable_ids.length > 1 && result.specification.observables.length !== Object.keys(result.specification.outputs).length ?
            <p className="card__status">Export is blocked: equivalence was not proved across all outputs. Revise the requirement and analyze again.</p> :
            <ExportControls ids={current.viable_ids} result={result} state={state} actions={actions} presentation={presentation} />
        ) : <p className="card__status">{current?.status === 'INCONCLUSIVE' ?
          'Export is blocked: clarification could not establish a single behavior. Revise the requirement and analyze again.' :
          'Resolve the requirement before exporting acceptance tests.'}</p>}
      </div>
    </section>
  );
}

function saveAcceptanceZip(archive: Blob) {
  const url = URL.createObjectURL(archive);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'counterspec-acceptance.zip';
  try { link.click(); } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
}

function ExportControls({ ids, result, state, actions, presentation }: {
  ids: readonly string[]; result: AnalyzeResponse; state: ExplorationState; actions: ExplorationActions; presentation: ExamplePresentation;
}) {
  const [choice, setChoice] = useState('');
  const id = ids.length === 1 ? ids[0] : ids.includes(choice) ? choice : '';
  const pending = state.download.status === 'loading';
  const label = (candidate: string) => {
    const index = result.specification.interpretations.findIndex(item => item.id === candidate);
    return `Interpretation ${index + 1} · ${presentation.interpretationLabels[candidate]?.name ?? candidate}`;
  };
  return (
    <div className="export-controls">
      <p className="card__status">Confirm the intended interpretation to download its clarified requirement and pytest suite.</p>
      {ids.length === 1 ? <p>Interpretation to confirm: <strong>{label(id)}</strong></p> : (
        <label className="typed-field">Interpretation to confirm
          <select disabled={pending} value={id} onChange={event => setChoice(event.target.value)}>
            <option value="">Choose…</option>
            {ids.map(candidate => <option key={candidate} value={candidate}>{label(candidate)}</option>)}
          </select>
        </label>
      )}
      <button className="button-primary" type="button" disabled={!id || pending}
        onClick={() => actions.confirmExport(id, saveAcceptanceZip)}><Icon name="download" size={15} /> Confirm and download ZIP</button>
      <RequestNotice request={state.download} operation="Download" />
      {state.download.status === 'ready' ? <p role="status">Acceptance ZIP sent to your browser for download.</p> : null}
    </div>
  );
}
