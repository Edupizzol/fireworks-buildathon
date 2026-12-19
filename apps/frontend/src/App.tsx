import { useMemo, useState } from 'react';
import type { Evaluation } from './exploration/api.ts';
import { AppHeader } from './components/AppHeader.tsx';
import { AssumptionsPanel } from './components/AssumptionsPanel.tsx';
import { BranchExplorer } from './components/BranchExplorer.tsx';
import { ComparisonPanel, type ScopeOption } from './components/ComparisonPanel.tsx';
import { CounterexamplePanel } from './components/CounterexamplePanel.tsx';
import { EvidencePanel } from './components/EvidencePanel.tsx';
import { ExampleSelector } from './components/ExampleSelector.tsx';
import { ExecutionTrace } from './components/ExecutionTrace.tsx';
import { InterpretationCards } from './components/InterpretationCards.tsx';
import { ObservableResults } from './components/ObservableResults.tsx';
import { RequirementText } from './components/RequirementText.tsx';
import { examples, fixtureData, findExample } from './fixtures/index.ts';
import { useBackendHealth } from './health.ts';
import { differingObservables, formatObservableList } from './prototype/format.ts';
import type { StaticExample } from './prototype/types.ts';

function defaultCase(example: StaticExample) {
  return example.cases.find(item => item.isCounterexample) ?? example.cases[0];
}

function defaultInterpretation(example: StaticExample) {
  return example.specification.interpretations[0]?.id ?? null;
}

export function App() {
  const health = useBackendHealth();
  const [exampleId, setExampleId] = useState(examples[0].id);
  const [selectedId, setSelectedId] = useState<string | null>(defaultInterpretation(examples[0]));
  const [selectedCaseId, setSelectedCaseId] = useState<string>(defaultCase(examples[0])?.id ?? '');
  const [activeScopeId, setActiveScopeId] = useState<string>('primary');
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);

  const example = useMemo(() => findExample(exampleId), [exampleId]);
  const scopeOptions = useMemo<ScopeOption[]>(() => [
    {
      id: 'primary',
      label: `Fixture scope · ${formatObservableList(example.specification.observables)}`,
      note: 'Uses the observables declared by the fixture. Domains and observables bound every equivalence claim.',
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
  const selectedInterpretation = interpretations.find(item => item.id === selectedId) ?? interpretations[0] ?? null;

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

  function selectExample(id: string) {
    const next = findExample(id);
    setExampleId(next.id);
    setSelectedId(defaultInterpretation(next));
    setSelectedCaseId(defaultCase(next)?.id ?? '');
    setActiveScopeId('primary');
    setSelectedEvidenceId(null);
  }

  return (
    <div className="app">
      <AppHeader health={health} />
      <main className="page">
        <section className="panel example-bar" aria-label="Example selection">
          <ExampleSelector examples={examples} activeId={example.id} onChange={selectExample} />
          <div className="example-meta">
            <span className="meta-chip">{example.domainSummary}</span>
            <span className="meta-chip meta-chip--amber">{example.disagreementSummary}</span>
            <span className="meta-chip meta-chip--quiet">Fixture snapshot · no live extraction</span>
          </div>
        </section>

        <div
          id="example-panel"
          role="tabpanel"
          aria-labelledby={`example-tab-${example.id}`}
          className="example-panel"
        >
          <section className="panel requirement-panel" aria-labelledby="requirement-heading">
            <div className="panel-heading">
              <div>
                <p className="panel-kicker">Requirement text</p>
                <h2 id="requirement-heading">{example.label} example</h2>
              </div>
              <span className="panel-meta">Highlighted spans are source evidence</span>
            </div>
            <RequirementText
              source={example.specification.source}
              evidence={example.specification.source_evidence}
              ambiguities={example.specification.ambiguities}
              selectedEvidenceId={selectedEvidenceId}
              onSelectEvidence={setSelectedEvidenceId}
              presentation={example.presentation}
            />
          </section>

          <div className="workbench-grid">
            <div className="workbench-column">
              <InterpretationCards
                specification={example.specification}
                selectedId={selectedInterpretation?.id ?? null}
                onSelect={setSelectedId}
                comparison={activeComparison}
                presentation={example.presentation}
              />
              <BranchExplorer
                specification={example.specification}
                selectedId={selectedInterpretation?.id ?? null}
                onSelect={setSelectedId}
                comparison={activeComparison}
                presentation={example.presentation}
              />
            </div>
            <div className="workbench-column">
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
              />
              <ObservableResults
                specification={example.specification}
                evaluations={evaluations}
                selectedId={selectedInterpretation?.id ?? null}
                onSelect={setSelectedId}
                observables={activeObservables}
                presentation={example.presentation}
              />
            </div>
          </div>

          <div className="details-grid">
            <ExecutionTrace
              specification={example.specification}
              interpretation={selectedInterpretation}
              evaluation={selectedEvaluation}
              caseLabel={currentCase?.label}
            />
            <ComparisonPanel
              specification={example.specification}
              comparison={activeComparison}
              scopeOptions={scopeOptions}
              activeScopeId={activeScope.id}
              onScopeChange={setActiveScopeId}
              selectedId={selectedInterpretation?.id ?? null}
              onSelectInterpretation={setSelectedId}
              stateSamples={fixtureData.stateSamples}
            />
          </div>

          <div className="details-grid details-grid--evidence">
            <EvidencePanel
              specification={example.specification}
              selectedEvidenceId={selectedEvidenceId}
              onSelectEvidence={setSelectedEvidenceId}
              onSelectInterpretation={setSelectedId}
              presentation={example.presentation}
            />
            <AssumptionsPanel
              assumptions={example.specification.assumptions}
              notes={example.presentation.notes}
            />
          </div>
        </div>
      </main>
      <footer className="app-footer">
        <p>
          <strong>Static example mode.</strong> Verified snapshot generated from committed CSL fixtures and oracles.
          No live extraction or API analysis runs on this page.
        </p>
        <p>{fixtureData.generatedFrom}</p>
      </footer>
    </div>
  );
}
