import { useMemo, useState } from 'react';
import type { Evaluation } from './exploration/api.ts';
import { AppHeader } from './components/AppHeader.tsx';
import { AssumptionsPanel } from './components/AssumptionsPanel.tsx';
import { BranchExplorer } from './components/BranchExplorer.tsx';
import { ComparisonPanel, type ScopeOption } from './components/ComparisonPanel.tsx';
import { Disclosure } from './components/Disclosure.tsx';
import { CounterexamplePanel } from './components/CounterexamplePanel.tsx';
import { DivergenceExplorer } from './components/DivergenceExplorer.tsx';
import { EvidencePanel } from './components/EvidencePanel.tsx';
import { ExampleSelector } from './components/ExampleSelector.tsx';
import { ExecutionTrace } from './components/ExecutionTrace.tsx';
import { InterpretationCards } from './components/InterpretationCards.tsx';
import { ObservableResults } from './components/ObservableResults.tsx';
import { RequirementText } from './components/RequirementText.tsx';
import { examples, fixtureData, findExample } from './fixtures/index.ts';
import { useBackendHealth } from './health.ts';
import { witnessChoices } from './prototype/divergence.ts';
import { differingObservables, fieldLabel } from './prototype/format.ts';
import type { StaticExample } from './prototype/types.ts';

function defaultCase(example: StaticExample) {
  return example.cases.find(item => item.isCounterexample) ?? example.cases[0];
}

export default function StaticExamples() {
  const health = useBackendHealth();
  const initial = findExample(new URLSearchParams(window.location.search).get('example') ?? '');
  const [exampleId, setExampleId] = useState(initial.id);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState<string>(defaultCase(initial)?.id ?? '');
  const [activeScopeId, setActiveScopeId] = useState<string>('primary');
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);

  const example = useMemo(() => findExample(exampleId), [exampleId]);
  const choices = useMemo(() => (example.report ? witnessChoices(example.report) : []), [example]);
  const scopeOptions = useMemo<ScopeOption[]>(() => [
    {
      id: 'primary',
      label: 'Declared outputs',
      note: 'Compares every observable declared by the fixture. Domains and observables bound every equivalence claim.',
      observables: example.specification.observables,
      comparison: example.comparison,
    },
    ...example.alternateScopes,
  ], [example]);
  const activeScope = scopeOptions.find(option => option.id === activeScopeId) ?? scopeOptions[0];
  const activeComparison = activeScope.comparison;
  const currentCase = example.cases.find(item => item.id === selectedCaseId) ??
    defaultCase(example) ?? example.cases[0];
  const interpretations = example.specification.interpretations;
  const selectedInterpretation = interpretations.find(item => item.id === selectedId) ?? null;

  const evaluations = useMemo<Evaluation[]>(() => {
    if (!currentCase) return [];
    return interpretations
      .map(item => currentCase.evaluations[item.id])
      .filter((item): item is Evaluation => Boolean(item));
  }, [currentCase, interpretations]);

  const selectedEvaluation = selectedInterpretation && currentCase
    ? currentCase.evaluations[selectedInterpretation.id] ?? null
    : null;
  const activeObservables = activeComparison.observables;
  const activeDiffering = useMemo(
    () => differingObservables(activeObservables, evaluations),
    [activeObservables, evaluations],
  );
  const equivalentScope = activeComparison.pairs.length > 0 &&
    activeComparison.pairs.every(pair => pair.status === 'EQUIVALENT_WITHIN_DOMAIN');
  const isCanonicalCase = Boolean(currentCase && example.presentation.counterexample.caseId === currentCase.id);
  const minimized = isCanonicalCase && example.presentation.counterexample.minimized;

  const trace = selectedInterpretation
    ? `${presentationName(example, selectedInterpretation.id)}${currentCase ? ` · ${currentCase.label}` : ''}`
    : 'No interpretation selected';

  function selectExample(id: string) {
    const next = findExample(id);
    setExampleId(next.id);
    setSelectedId(null);
    setSelectedCaseId(defaultCase(next)?.id ?? '');
    setActiveScopeId('primary');
    setSelectedEvidenceId(null);
  }

  function toggleEvidence(id: string) {
    setSelectedEvidenceId(previous => (previous === id ? null : id));
  }

  return (
    <div className="app">
      <a className="skip-link" href="#example-panel">Skip to example</a>
      <AppHeader health={health} staticExamples />
      <main className="page">
        <div className="toolbar">
          <ExampleSelector examples={examples} activeId={example.id} onChange={selectExample} />
        </div>

        <div
          id="example-panel"
          role="tabpanel"
          aria-labelledby={`example-tab-${example.id}`}
          className="example-panel"
          data-example={example.id}
          tabIndex={-1}
        >
          <div className="hero">
            <section className="requirement" aria-labelledby="requirement-heading">
              <div className="requirement__bar">
                <h2 id="requirement-heading" className="requirement__label">Requirement</h2>
                <p className="requirement__domain">{example.domainSummary}</p>
              </div>
              <RequirementText
                source={example.specification.source}
                evidence={example.specification.source_evidence}
                ambiguities={example.specification.ambiguities}
                selectedEvidenceId={selectedEvidenceId}
                onSelectEvidence={toggleEvidence}
                presentation={example.presentation}
              />
            </section>

            <CounterexamplePanel
              specification={example.specification}
              inputs={currentCase?.inputs ?? {}}
              evaluations={evaluations}
              differingObservables={activeDiffering}
              observables={activeObservables}
              minimized={minimized}
              equivalentScope={equivalentScope}
              presentation={example.presentation}
              cases={example.cases}
              selectedCaseId={currentCase?.id}
              onSelectCase={setSelectedCaseId}
              disagreementSummary={example.disagreementSummary}
            />
          </div>

          {choices.length ? (
            <DivergenceExplorer key={example.id} specification={example.specification} choices={choices}
              hint="An independent solver witness for one pair of readings. It does not follow the example input chosen above."
              presentation={example.presentation} selectedEvidenceId={selectedEvidenceId} onSelectEvidence={toggleEvidence} />
          ) : null}

          <InterpretationCards
            specification={example.specification}
            selectedId={selectedInterpretation?.id ?? null}
            onSelect={setSelectedId}
            comparison={activeComparison}
            presentation={example.presentation}
          />

          <section className="section details" aria-labelledby="details-heading">
            <div className="section-heading">
              <h2 id="details-heading">Technical details</h2>
              <p className="section-hint">Traces, solver evidence and the raw CSL behind every result.</p>
            </div>
            <div className="detail-list">
              <Disclosure
                title="All results"
                hint={`${Object.keys(example.specification.outputs).length} outputs · ${activeObservables.map(name => fieldLabel(example.presentation, 'outputs', name)).join(', ')} compared`}
              >
                <ObservableResults
                  specification={example.specification}
                  evaluations={evaluations}
                  selectedId={selectedInterpretation?.id ?? null}
                  onSelect={setSelectedId}
                  observables={activeObservables}
                  presentation={example.presentation}
                />
              </Disclosure>
              <Disclosure title="Execution trace" hint={trace}>
                <ExecutionTrace
                  specification={example.specification}
                  interpretation={selectedInterpretation}
                  evaluation={selectedEvaluation}
                  caseLabel={currentCase?.label}
                />
              </Disclosure>
              <Disclosure
                title="Solver verification and equivalence"
                hint={`${activeComparison.pairs.length} pair${activeComparison.pairs.length === 1 ? '' : 's'} checked · scope: ${activeScope.label}`}
              >
                <ComparisonPanel
                  specification={example.specification}
                  comparison={activeComparison}
                  scopeOptions={scopeOptions}
                  activeScopeId={activeScope.id}
                  onScopeChange={setActiveScopeId}
                  selectedId={selectedInterpretation?.id ?? null}
                  onSelectInterpretation={setSelectedId}
                  stateSamples={fixtureData.stateSamples}
                  presentation={example.presentation}
                />
              </Disclosure>
              <Disclosure
                title="Decision branches"
                hint={`${example.specification.ambiguities.length} ambiguit${example.specification.ambiguities.length === 1 ? 'y' : 'ies'} · ${interpretations.length} interpretations`}
              >
                <BranchExplorer
                  specification={example.specification}
                  selectedId={selectedInterpretation?.id ?? null}
                  onSelect={setSelectedId}
                  comparison={activeComparison}
                  presentation={example.presentation}
                />
              </Disclosure>
              <Disclosure title="Source evidence" hint={`${example.specification.source_evidence.length} highlighted spans`}>
                <EvidencePanel
                  specification={example.specification}
                  selectedEvidenceId={selectedEvidenceId}
                  onSelectEvidence={toggleEvidence}
                  onSelectInterpretation={setSelectedId}
                  presentation={example.presentation}
                />
              </Disclosure>
              <Disclosure
                title="Assumptions and oracle notes"
                hint={`${example.specification.assumptions.length} assumptions · ${example.presentation.notes.length} notes`}
              >
                <AssumptionsPanel
                  assumptions={example.specification.assumptions}
                  notes={example.presentation.notes}
                />
              </Disclosure>
            </div>
          </section>
        </div>
      </main>
      <footer className="app-footer">
        <p>
          <strong>Static example mode.</strong> Verified snapshot generated from committed CSL fixtures and oracles.
          No live extraction or API analysis runs on this page. <a href="./">Open workbench</a>
        </p>
        <p className="app-footer__meta">{fixtureData.generatedFrom} · CSL v1</p>
      </footer>
    </div>
  );
}

function presentationName(example: StaticExample, id: string): string {
  return example.presentation.interpretationLabels[id]?.name ?? id;
}
