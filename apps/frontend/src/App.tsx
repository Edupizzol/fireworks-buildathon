import { useState } from 'react';
import { AppHeader } from './components/AppHeader.tsx';
import { AssumptionsPanel } from './components/AssumptionsPanel.tsx';
import { BranchExplorer } from './components/BranchExplorer.tsx';
import { ComparisonPanel } from './components/ComparisonPanel.tsx';
import { Disclosure } from './components/Disclosure.tsx';
import { DivergenceExplorer } from './components/DivergenceExplorer.tsx';
import { EvidencePanel } from './components/EvidencePanel.tsx';
import { ExecutionTrace } from './components/ExecutionTrace.tsx';
import { RequestNotice, TypedInputs, type ExplorationActions } from './components/ExplorationControls.tsx';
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

export function App() {
  const health = useBackendHealth();
  const { state, actions } = useExploration({ initialText: presets[0].text });
  const result = state.analysis.status === 'ready' ? state.analysis.result : null;
  // Witness and evidence selection are shared by the hero, the divergence explorer and the requirement text.
  // They are tied to the analysis they were made for, so a new analysis starts from the defaults.
  const [selection, setSelection] = useState<{ result: AnalyzeResponse | null; pair: number; version: WitnessVersion; evidence: string | null }>(
    { result: null, pair: 0, version: 'original', evidence: null });
  const current = selection.result === result ? selection : { result, pair: 0, version: 'original' as WitnessVersion, evidence: null };
  const update = (patch: Partial<Omit<typeof current, 'result'>>) => setSelection({ ...current, ...patch });
  const toggleEvidence = (id: string) => update({ evidence: current.evidence === id ? null : id });
  const choices = result ? witnessChoices(result.comparison) : [];
  return (
    <div className="app">
      <a className="skip-link" href="#requirement">Skip to requirement</a>
      <AppHeader health={health} mode={result?.mode} />
      <main className="page">
        <div className="toolbar workbench-actions">
          <div className="preset-buttons" role="group" aria-label="Requirement presets">
          {presets.map(preset => (
            <button type="button" className="case-button" key={preset.label} aria-pressed={preset.text === state.text}
              onClick={() => actions.setText(preset.text)}>{preset.label}</button>
          ))}
          </div>
          <a className="case-button" href="?view=fixtures">Offline fixtures</a>
        </div>
        <div className="example-panel">
          <div className="hero">
            <section className="requirement" aria-labelledby="requirement-heading">
              <div className="requirement__bar">
                <h2 id="requirement-heading" className="requirement__label"><label htmlFor="requirement">Requirement</label></h2>
              </div>
              <form className="requirement-editor" onSubmit={event => { event.preventDefault(); actions.analyze(); }}>
                <textarea id="requirement" rows={5} value={state.text} onChange={event => actions.setText(event.target.value)} />
                <button className="case-button" type="submit" disabled={!state.text.trim() || state.analysis.status === 'loading'}>Analyze requirement</button>
              </form>
              {result ? <HighlightedSource result={result} selected={current.evidence} onSelect={toggleEvidence} /> : null}
            </section>
            {result ? (
              <VerifiedWitnesses specification={result.specification} comparison={result.comparison} onLoad={actions.loadInputs}
                pairIndex={current.pair} onPairChange={pair => update({ pair })} version={current.version} />
            ) : (
              <section className="panel">
                <h2>Explore possible interpretations</h2>
                <p>Analyze the requirement to see what the backend can verify. Presets load text only.</p>
                <RequestNotice request={state.analysis} operation="Analysis" onRetry={() => actions.retry('analysis')} />
              </section>
            )}
          </div>
          {result && choices.length ? (
            <DivergenceExplorer specification={result.specification} choices={choices} provenance={result.provenance}
              pairIndex={current.pair} onPairChange={pair => update({ pair })} showPairPicker={false}
              version={current.version} onVersionChange={version => update({ version })}
              selectedEvidenceId={current.evidence} onSelectEvidence={toggleEvidence} />
          ) : null}
          {result ? <AnalysisDetails result={result} state={state} actions={actions} /> : null}
        </div>
      </main>
      <footer className="app-footer"><p>CSL v1 · Interpretations are never chosen automatically.</p></footer>
    </div>
  );
}

function HighlightedSource({ result, selected, onSelect: toggle }: {
  result: AnalyzeResponse; selected: string | null; onSelect: (id: string) => void;
}) {
  const spec = result.specification;
  return (
    <>
      <RequirementText source={spec.source} evidence={spec.source_evidence} ambiguities={spec.ambiguities}
        selectedEvidenceId={selected} onSelectEvidence={toggle} />
      <Disclosure title="Source evidence" hint={`${spec.source_evidence.length} highlighted spans`}>
        <EvidencePanel specification={spec} selectedEvidenceId={selected} onSelectEvidence={toggle} />
      </Disclosure>
    </>
  );
}

function AnalysisDetails({ result, state, actions }: {
  result: AnalyzeResponse; state: ExplorationState; actions: ExplorationActions;
}) {
  const spec = result.specification;
  const comparison = toComparisonView(result.comparison);
  const viableIds = state.acceptedClarification?.clarification.viable_ids;
  const interpretation = spec.interpretations.find(item => item.id === state.selectedId) ?? null;
  const evaluated = state.evaluation.status === 'ready' ? state.evaluation.result : null;
  return (
    <>
      {result.limitations.length ? <ul>{result.limitations.map((note, i) => <li key={i}>{note}</li>)}</ul> : null}
      <InterpretationCards specification={spec} selectedId={state.selectedId} onSelect={actions.selectCandidate}
        comparison={comparison} viableIds={viableIds} />
      {spec.interpretations.length >= 2 ? <ImpactPanel specification={spec} onLoad={actions.loadInputs} /> : null}
      <ClarificationPanel result={result} state={state} actions={actions} />
      <section className="section" aria-labelledby="evaluate-title">
        <div className="section-heading"><h2 id="evaluate-title">Try concrete inputs</h2></div>
        <TypedInputs specification={spec} state={state} actions={actions} />
        {!interpretation ? <p>Select a candidate to evaluate. Loading a witness only fills the inputs.</p> : <p>Selected candidate: {interpretation.id}</p>}
        <RequestNotice request={state.evaluation} operation="Evaluation" onRetry={() => actions.retry('evaluation')} />
        {evaluated ? (
          <>
            <p>{modeLabel(evaluated.mode)} · Concrete evaluation</p>
            {evaluated.limitations.map((note, i) => <p key={i}>{note}</p>)}
            <ObservableResults specification={spec} evaluations={[evaluated.evaluation]} selectedId={state.selectedId}
              observables={evaluated.evaluation.observables} />
            <Disclosure title="Execution trace" hint={interpretation?.id ?? ''}>
              <ExecutionTrace specification={spec} interpretation={interpretation} evaluation={evaluated.evaluation} />
            </Disclosure>
          </>
        ) : null}
      </section>
      <section className="section details" aria-labelledby="details-heading">
        <div className="section-heading"><h2 id="details-heading">Technical details</h2></div>
        <div className="detail-list">
          <Disclosure title="Solver verification and equivalence" hint={`${comparison.pairs.length} pair comparisons`}>
            <ComparisonPanel specification={spec} comparison={comparison} />
          </Disclosure>
          <Disclosure title="Decision branches" hint={`${spec.ambiguities.length} ambiguities`}>
            <BranchExplorer specification={spec} selectedId={state.selectedId} onSelect={actions.selectCandidate}
              comparison={comparison} viableIds={viableIds} />
          </Disclosure>
          <Disclosure title="Assumptions" hint={`${spec.assumptions.length} recorded`}>
            <AssumptionsPanel assumptions={spec.assumptions} />
          </Disclosure>
        </div>
      </section>
    </>
  );
}

function ClarificationPanel({ result, state, actions }: {
  result: AnalyzeResponse; state: ExplorationState; actions: ExplorationActions;
}) {
  const accepted = state.acceptedClarification;
  const current = accepted?.clarification;
  const pending = state.clarification.status === 'loading';
  const question = current?.status === 'QUESTION' ? current.question : undefined;
  const pair = accepted?.comparison.pairs.find(pair => pair.status === 'DIVERGENT' && question?.witness_pair?.every(
    id => pair.interpretation_ids.includes(id),
  ));
  return (
    <section className="section panel" aria-labelledby="clarification-title">
      <div className="panel-heading"><h2 id="clarification-title">Clarification</h2></div>
      <RequestNotice request={state.clarification} operation="Clarification" onRetry={() => actions.retry('clarification')} />
      {!accepted || !current ? (
        state.clarification.status === 'idle' ? <button className="case-button" type="button" onClick={actions.startClarification}>Start clarification</button> : null
      ) : (
        <>
          <p>{modeLabel(accepted.mode)} · {current.status === 'RESOLVED' ? 'Resolved behavior' : current.status === 'INCONCLUSIVE' ? 'Inconclusive' : 'Question'}</p>
          <p>Remaining candidates: {current.viable_ids.join(', ') || 'none'}</p>
          {[...accepted.limitations, ...current.limitations].map((note, i) => <p key={i}>{note}</p>)}
          {question ? (
            <>
              <p><strong>{question.prompt}</strong></p>
              {pair ? <Disclosure title="Question witness" hint={pair.interpretation_ids.join(' ↔ ')}>
                <VerifiedWitnesses specification={result.specification} comparison={{ ...accepted.comparison, pairs: [pair] }} onLoad={actions.loadInputs} />
              </Disclosure> : null}
              <div className="workbench-actions" role="group" aria-label="Clarification options">
                {question.options.map(option => <button className="case-button" type="button" key={option}
                  disabled={pending} onClick={() => actions.answer(option)}>{option}</button>)}
              </div>
            </>
          ) : null}
          <h3>Decision history</h3>
          {current.history.length ? (
            <>
              <ol>{current.history.map(({ answer, rationale, eliminated_ids, remaining_ids }, i) => (
                <li key={i}><strong>{answer.ambiguity_id}: {answer.option_id}</strong> — {rationale}
                  <br />Eliminated: {eliminated_ids.join(', ') || 'none'} · Remaining: {remaining_ids.join(', ') || 'none'}</li>
              ))}</ol>
              <button className="case-button" type="button" disabled={pending} onClick={actions.undo}>Undo last decision</button>
            </>
          ) : <p>No accepted decisions yet.</p>}
        </>
      )}
      {state.clarification.status === 'ready' && current?.status === 'RESOLVED' && current.viable_ids.length > 0 ? (
        current.viable_ids.length > 1 && result.specification.observables.length !== Object.keys(result.specification.outputs).length ?
          <p>Export is blocked: equivalence was not proved across all outputs. Revise the requirement and analyze again.</p> :
          <ExportControls ids={current.viable_ids} result={result} state={state} actions={actions} />
      ) : <p>{current?.status === 'INCONCLUSIVE' ?
        'Export is blocked: clarification could not establish a single behavior. Revise the requirement and analyze again.' :
        'Resolve the requirement before exporting acceptance tests.'}</p>}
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

function ExportControls({ ids, result, state, actions }: {
  ids: readonly string[]; result: AnalyzeResponse; state: ExplorationState; actions: ExplorationActions;
}) {
  const [choice, setChoice] = useState('');
  const id = ids.length === 1 ? ids[0] : ids.includes(choice) ? choice : '';
  const pending = state.download.status === 'loading';
  const label = (candidate: string) => {
    const index = result.specification.interpretations.findIndex(item => item.id === candidate);
    const decisions = Object.values(result.specification.interpretations[index]?.decisions ?? {});
    return `Interpretation ${index + 1}${decisions.length ? ` · ${decisions.join(', ')}` : ''}`;
  };
  return (
    <div>
      <h3>Export acceptance tests</h3>
      <p>Confirm the intended candidate to download its clarified requirement and pytest suite.</p>
      {ids.length === 1 ? <p>Candidate to confirm: {label(id)}</p> : (
        <label>Candidate to confirm
          <select disabled={pending} value={id} onChange={event => setChoice(event.target.value)}>
            <option value="">Choose…</option>
            {ids.map(candidate => <option key={candidate} value={candidate}>{label(candidate)}</option>)}
          </select>
        </label>
      )}
      <button className="case-button" type="button" disabled={!id || pending}
        onClick={() => actions.confirmExport(id, saveAcceptanceZip)}>Confirm and download ZIP</button>
      <RequestNotice request={state.download} operation="Download" />
      {state.download.status === 'ready' ? <p role="status">Acceptance ZIP sent to your browser for download.</p> : null}
    </div>
  );
}
