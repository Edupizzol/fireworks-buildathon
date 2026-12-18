import { AnalysisApiError } from './api.ts';
import type { AnalysisClient, AnalyzeResponse, Answer, ClarifyResponse, EvaluateResponse, RequestError } from './api.ts';
import type { InputValues } from './csl.ts';
import { formatInput, parseInputs } from './inputs.ts';
import type { InputDraft, ParsedInputs } from './inputs.ts';

export type RequestState<T> = Readonly<
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'ready'; result: T }
  | { status: 'error'; error: RequestError }
>;
type Operation = 'analysis' | 'evaluation' | 'clarification';
type Drafts = Readonly<Partial<Record<string, InputDraft>>>;
export type ExplorationState = Readonly<{
  text: string;
  analysis: RequestState<AnalyzeResponse>;
  selectedId: string | null;
  drafts: Drafts;
  inputs: ParsedInputs | null;
  evaluation: RequestState<EvaluateResponse>;
  clarification: RequestState<ClarifyResponse>;
  // The last accepted decision history remains visible while a new one is pending or fails.
  acceptedClarification: ClarifyResponse | null;
}>;
const idle = { status: 'idle' } as const;
const loading = { status: 'loading' } as const;
const initial = (text: string): ExplorationState => ({
  text, analysis: idle, selectedId: null, drafts: {}, inputs: null,
  evaluation: idle, clarification: idle, acceptedClarification: null,
});
const errorState = (error: unknown) => ({
  status: 'error' as const,
  error: error instanceof AnalysisApiError ? error.detail :
    { error: 'network_error' as const, message: 'Analysis request failed.' },
});

export function createExplorationStore(
  client: Pick<AnalysisClient, 'analyze' | 'evaluate' | 'clarify'>,
  { initialText = '', debounceMs = 200 } = {},
) {
  let state = initial(initialText);
  let lastMinimize = true;
  let proposed: readonly Answer[] = [];
  const listeners = new Set<() => void>();
  const active = new Map<Operation, AbortController>();

  function update(patch: Partial<ExplorationState>) {
    state = { ...state, ...patch };
    for (const listener of listeners) listener();
  }
  function cancel(operation: Operation) {
    active.get(operation)?.abort();
    active.delete(operation);
  }
  function run<T>(operation: Operation, request: (signal: AbortSignal) => Promise<T>,
                  accept: (result: T) => void, patch: Partial<ExplorationState>, delay = 0) {
    const controller = new AbortController();
    active.set(operation, controller);
    const { signal } = controller;
    update({ ...patch, [operation]: loading });
    if (signal.aborted) return;
    async function execute() {
      try {
        const result = await request(signal);
        if (!signal.aborted) accept(result);
      } catch (error) {
        if (!signal.aborted) update({ [operation]: errorState(error) });
      } finally {
        if (active.get(operation) === controller) active.delete(operation);
      }
    }
    if (delay > 0) {
      const timer = setTimeout(() => void execute(), delay);
      signal.addEventListener('abort', () => clearTimeout(timer), { once: true });
    } else void execute();
  }
  function specification() {
    return state.analysis.status === 'ready' ? state.analysis.result.specification : null;
  }
  function resetRequests() {
    for (const operation of active.keys()) cancel(operation);
    proposed = [];
  }
  function analyze(minimize = true) {
    const { text } = state;
    if (!text.trim()) return;
    lastMinimize = minimize;
    resetRequests();
    run('analysis', signal => client.analyze({ text, minimize }, signal), result => {
      update({ analysis: { status: 'ready', result }, inputs: parseInputs(result.specification, {}) });
    }, initial(text));
  }

  function evaluate(selectedId: string | null, drafts: Drafts, delay = 0) {
    const spec = specification();
    if (!spec) return;
    cancel('evaluation');
    const inputs = parseInputs(spec, drafts);
    if (selectedId === null || inputs.status !== 'ready') {
      update({ selectedId, drafts, inputs, evaluation: idle });
      return;
    }
    run('evaluation', signal => client.evaluate({ specification: spec, interpretation_id: selectedId, inputs: inputs.values }, signal),
      result => update({ evaluation: { status: 'ready', result } }), { selectedId, drafts, inputs }, delay);
  }
  function changeSelection(id: string | null) {
    const spec = specification();
    if (!spec || state.selectedId === id) return;
    const viable = state.acceptedClarification?.clarification.viable_ids;
    if (id !== null && (!spec.interpretations.some(item => item.id === id) || (viable && !viable.includes(id)))) return;
    evaluate(id, state.drafts);
  }

  function clarify(answers: readonly Answer[]) {
    const spec = specification();
    if (!spec || state.clarification.status === 'loading') return;
    proposed = answers;
    run('clarification', signal => client.clarify({ specification: spec, answers }, signal), result => {
      const { selectedId } = state;
      const eliminated = selectedId !== null && !result.clarification.viable_ids.includes(selectedId);
      if (eliminated) cancel('evaluation');
      update({ clarification: { status: 'ready', result }, acceptedClarification: result,
        ...(eliminated ? { selectedId: null, evaluation: idle } : {}),
      });
    }, {});
  }
  const history = () => state.acceptedClarification?.clarification.history.map(step => step.answer) ?? [];

  return {
    getSnapshot: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    setText(text: string) {
      if (text === state.text) return;
      resetRequests();
      update(initial(text));
    },
    analyze,
    selectCandidate: changeSelection,
    setInput(name: string, draft: InputDraft | undefined) {
      const spec = specification();
      if (!spec || !Object.hasOwn(spec.inputs, name)) return;
      evaluate(state.selectedId, { ...state.drafts, [name]: draft }, debounceMs);
    },
    loadInputs(values: InputValues) {
      const spec = specification();
      if (!spec) return;
      const drafts = Object.fromEntries(Object.entries(spec.inputs).flatMap(([name, decl]) =>
        Object.hasOwn(values, name) ? [[name, formatInput(decl, values[name])]] : []));
      evaluate(state.selectedId, drafts);
    },
    startClarification() { if (!state.acceptedClarification) clarify([]); },
    answer(optionId: string) {
      const accepted = state.acceptedClarification?.clarification;
      const question = accepted?.status === 'QUESTION' ? accepted.question : undefined;
      if (question?.options.includes(optionId)) clarify([...history(), { ambiguity_id: question.ambiguity_id, option_id: optionId }]);
    },
    undo() {
      const answers = history();
      if (answers.length) clarify(answers.slice(0, -1));
    },
    retry(operation: Operation) {
      if (state[operation].status !== 'error') return;
      if (operation === 'analysis') analyze(lastMinimize);
      else if (operation === 'evaluation') evaluate(state.selectedId, state.drafts);
      else clarify(proposed);
    },
    cancelPending() {
      const patch: Partial<Record<Operation, typeof idle>> = {};
      for (const operation of active.keys()) {
        cancel(operation);
        if (state[operation].status === 'loading') patch[operation] = idle;
      }
      if (Object.keys(patch).length) update(patch);
    },
  };
}
