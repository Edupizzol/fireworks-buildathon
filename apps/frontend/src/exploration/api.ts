import type { Simulation } from '../impact/types.ts';
import { backendUrl } from '../config.ts';
import type { InputValues, Interpretation, Provenance, Specification, Value } from './csl.ts';

export type Mode = 'live' | 'fixture';
export const modeLabel = (mode: Mode) => mode === 'fixture' ? 'Fixture mode (not live)' : 'Live';
type Result = Readonly<{ mode: Mode; limitations: readonly string[] }>;
type PairIds = readonly [string, string];
export type Evaluation = Readonly<{
  interpretation_id: string;
  outputs: Readonly<Record<string, Value>>;
  observables: readonly string[];
  trace: readonly Readonly<{
    path: string; op: string; result: Value; selected?: 'then_expr' | 'else_expr';
    short_circuit: boolean; reference?: string; cached: boolean;
  }>[];
}>;
export type Witness = Readonly<{
  inputs: InputValues;
  evaluations: readonly [Evaluation, Evaluation];
  differing_observables: readonly string[];
}>;
type Scores = Readonly<{ changed_inputs?: number; threshold_distance?: string; magnitude: string; tie_break: readonly number[] }>;
export type Pair = Readonly<{
  interpretation_ids: PairIds;
  status: 'DIVERGENT' | 'EQUIVALENT_WITHIN_DOMAIN' | 'UNKNOWN' | 'EMPTY_DOMAIN' |
    'UNSAFE_EVALUATION' | 'UNSUPPORTED' | 'REPLAY_FAILURE';
  timed_out: boolean;
  reason?: string;
  solver_elapsed_ms: number;
  counterexample?: Witness;
  minimization?: Readonly<{
    outcome: 'OPTIMAL' | 'TIMEOUT' | 'UNKNOWN' | 'REPLAY_FAILURE';
    minimality_proven: boolean;
    selected?: Witness;
    before?: Scores;
    after?: Scores;
    fallback_reason?: string;
  }>;
}>;
export type Comparison = Readonly<{
  scope_id: string;
  domains: Specification['domains'];
  observables: readonly string[];
  pairs: readonly Pair[];
  classes: readonly Readonly<{ representative_id: string; member_ids: readonly string[] }>[];
  relationships: readonly Readonly<{
    interpretation_ids: PairIds;
    kind: 'DIRECT_EQUIVALENCE' | 'TRANSITIVE_EQUIVALENCE' | 'VERIFIED_DIVERGENCE' | 'UNRESOLVED';
  }>[];
  unresolved_pairs: readonly PairIds[];
}>;
export type Answer = Readonly<{ ambiguity_id: string; option_id: string }>;
export type Clarification = Readonly<{
  status: 'QUESTION' | 'RESOLVED' | 'INCONCLUSIVE';
  viable_ids: readonly string[];
  history: readonly Readonly<{
    answer: Answer; remaining_ids: readonly string[]; eliminated_ids: readonly string[]; rationale: string;
  }>[];
  question?: Readonly<{ ambiguity_id: string; prompt: string; options: readonly string[]; witness_pair?: PairIds }>;
  limitations: readonly string[];
}>;

type SpecRequest = { specification: Specification };
type CandidateRequest = SpecRequest & { interpretation_id: string };
type ClarifyRequest = SpecRequest & { answers?: readonly Answer[] };
type CompareResponse = Result & Readonly<{ comparison: Comparison }>;
export type AnalyzeResponse = CompareResponse & Readonly<{ specification: Specification; provenance?: Provenance }>;
export type EvaluateResponse = Result & Readonly<{ domains: Specification['domains']; evaluation: Evaluation }>;
export type ClarifyResponse = CompareResponse & Readonly<{ clarification: Clarification }>;
type Routes = {
  '/analyze': [{ text: string; minimize?: boolean; language?: 'en' | 'pt-BR' }, AnalyzeResponse];
  '/interpretations/inspect': [CandidateRequest, Result & Readonly<{ interpretation: Interpretation }> &
    Pick<Specification, 'source' | 'source_evidence' | 'ambiguities' | 'definitions' | 'inputs' | 'domains' | 'outputs' | 'observables'>];
  '/compare': [SpecRequest & { interpretation_ids?: PairIds | null; minimize?: boolean }, CompareResponse];
  '/evaluate': [CandidateRequest & { inputs: InputValues }, EvaluateResponse];
  '/simulate': [SpecRequest & { interpretation_ids: PairIds; seed: number; sample_count?: number },
    Result & Readonly<{ simulation: Simulation }>];
  '/clarify': [ClarifyRequest, ClarifyResponse];
  '/export': [CandidateRequest & ClarifyRequest, Result & Readonly<{
    specification: Specification;
    interpretation_id: string;
    bundle: Readonly<{
      summary: string; signature: string; precision_notes: string; pytest_source: string;
      cases: readonly Readonly<{ id: string; inputs: InputValues; expected: InputValues }>[];
    }>;
  }>];
};
type Endpoint<P extends keyof Routes> = (body: Routes[P][0], signal?: AbortSignal) => Promise<Routes[P][1]>;
export type AnalysisClient = {
  analyze: Endpoint<'/analyze'>;
  inspect: Endpoint<'/interpretations/inspect'>;
  compare: Endpoint<'/compare'>;
  evaluate: Endpoint<'/evaluate'>;
  simulate: Endpoint<'/simulate'>;
  clarify: Endpoint<'/clarify'>;
  export: Endpoint<'/export'>;
  downloadExport: (body: CandidateRequest & ClarifyRequest, signal?: AbortSignal) => Promise<Blob>;
};

const failureCodes = [
  'invalid_request', 'invalid_specification', 'invalid_input', 'invalid_interpretation', 'missing_facts',
  'unsupported_specification', 'unavailable_dependency', 'dependency_failure', 'timeout', 'unresolved_specification',
  'unsafe_evaluation', 'inconsistent_comparisons', 'payload_too_large', 'unsupported_media_type',
] as const;
type Failure = typeof failureCodes[number];
type ErrorResponse = Readonly<{
  error: Failure;
  message: string;
  issues: readonly Readonly<{ code: string; path: string; message: string; details: Readonly<Record<string, unknown>> }>[];
  missing_facts: readonly string[];
  mode?: Mode;
  dependency?: 'semantic_validation' | 'extraction' | 'clarification' | 'export';
}>;
export type RequestError = ErrorResponse | Readonly<{
  error: 'network_error' | 'invalid_response' | 'http_error' | 'timeout';
  message: string;
  status?: number;
}>;
export class AnalysisApiError extends Error {
  readonly detail: RequestError;

  constructor(detail: RequestError) {
    super(detail.message);
    this.detail = detail;
    this.name = 'AnalysisApiError';
  }
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
function isWireError(value: unknown): value is ErrorResponse {
  return record(value) && failureCodes.some(code => code === value.error) && typeof value.message === 'string' &&
    Array.isArray(value.issues) && Array.isArray(value.missing_facts);
}

export function createAnalysisClient({
  baseUrl = backendUrl,
  fetcher = globalThis.fetch,
  timeoutMs,
}: { baseUrl?: string; fetcher?: typeof fetch; timeoutMs?: number } = {}): AnalysisClient {
  async function post(path: keyof Routes, body: unknown, signal?: AbortSignal, zip = false) {
    // Allow the full live extraction budget (including repair) before a client timeout.
    const timeout = AbortSignal.timeout(timeoutMs ?? (path === '/analyze' ? 50_000 : 10_000));
    const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;
    let response: Response;
    let data: unknown;
    try {
      response = await fetcher(new URL(path, baseUrl), {
        method: 'POST', body: JSON.stringify(body), signal: combined,
        headers: { 'Content-Type': 'application/json', Accept: zip ? 'application/zip' : 'application/json' },
      });
      if (zip && response.ok) {
        if (response.headers.get('Content-Type')?.split(';')[0].trim() === 'application/zip') {
          const blob = await response.blob();
          const magic = new Uint8Array(await blob.slice(0, 4).arrayBuffer());
          if ([0x50, 0x4b, 3, 4].every((byte, i) => magic[i] === byte)) data = blob;
        }
      } else {
        try {
          data = await response.json();
        } catch (error) {
          if (!(error instanceof SyntaxError)) throw error;
        }
      }
      combined.throwIfAborted();
    } catch {
      signal?.throwIfAborted();
      const operation = zip ? 'Download' : 'Analysis request';
      if (timeout.aborted) throw new AnalysisApiError({ error: 'timeout', message: `${operation} timed out.` });
      throw new AnalysisApiError({ error: 'network_error', message: zip ? 'Could not retrieve the acceptance ZIP.' : 'Could not reach the analysis API.' });
    }
    if (!response.ok) {
      throw new AnalysisApiError(isWireError(data) ? data : {
        error: response.status === 504 ? 'timeout' : 'http_error',
        message: `Analysis API returned HTTP ${response.status}.`, status: response.status,
      });
    }
    return data;
  }
  const endpoint = <P extends keyof Routes>(path: P, fields: readonly string[]): Endpoint<P> => async (body, signal) => {
    const data = await post(path, body, signal);
    // Trust the configured CS-09 server for nested schema validation; reject unrelated success envelopes.
    if (!record(data) || (data.mode !== 'live' && data.mode !== 'fixture') || !Array.isArray(data.limitations) ||
        !fields.every(field => Object.hasOwn(data, field))) {
      throw new AnalysisApiError({ error: 'invalid_response', message: 'Unexpected analysis API response.' });
    }
    return data as Routes[P][1];
  };
  return {
    analyze: endpoint('/analyze', ['specification', 'comparison']),
    inspect: endpoint('/interpretations/inspect', ['interpretation', 'source', 'source_evidence', 'ambiguities', 'definitions', 'inputs', 'domains', 'outputs', 'observables']),
    compare: endpoint('/compare', ['comparison']),
    evaluate: endpoint('/evaluate', ['domains', 'evaluation']),
    simulate: endpoint('/simulate', ['simulation']),
    clarify: endpoint('/clarify', ['clarification', 'comparison']),
    export: endpoint('/export', ['specification', 'interpretation_id', 'bundle']),
    async downloadExport(body, signal) {
      const data = await post('/export', body, signal, true);
      if (!(data instanceof Blob)) {
        throw new AnalysisApiError({ error: 'invalid_response', message: 'The server did not return an acceptance ZIP.' });
      }
      return data;
    },
  };
}
