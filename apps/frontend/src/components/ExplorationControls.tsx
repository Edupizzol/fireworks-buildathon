import { useId } from 'react';
import { modeLabel, type RequestError } from '../exploration/api.ts';
import type { Specification } from '../exploration/csl.ts';
import type { InputDraft, InputIssue } from '../exploration/inputs.ts';
import type { createExplorationStore, ExplorationState, RequestState } from '../exploration/state.ts';
import { formatDomain, formatDomainDisplay } from '../prototype/format.ts';
import type { ExamplePresentation } from '../prototype/types.ts';

export type ExplorationActions = ReturnType<typeof createExplorationStore>;
const inputMessages: Record<InputIssue, string> = {
  missing: 'Required for evaluation.', invalid: 'Enter a value of the declared type.',
  precision: 'Too many decimal places.', unsafe_integer: 'Value exceeds the exact numeric range.',
  out_of_domain: 'Value is outside the declared domain.',
};

export function TypedInputs({ specification, state, actions, presentation }: {
  specification: Specification; state: ExplorationState; actions: ExplorationActions; presentation?: ExamplePresentation;
}) {
  const prefix = useId();
  const entries = Object.entries(specification.inputs);
  return (
    <fieldset className="typed-inputs">
      <legend className="sr-only">Concrete inputs</legend>
      {!entries.length ? <p>No input variables are declared.</p> : null}
      {entries.map(([name, decl], index) => {
        const id = `${prefix}-${index}`;
        const draft = Object.hasOwn(state.drafts, name) ? state.drafts[name] : undefined;
        const issue = state.inputs?.status === 'blocked' && Object.hasOwn(state.inputs.issues, name)
          ? state.inputs.issues[name] : undefined;
        const set = (value: InputDraft | undefined) => actions.setInput(name, value);
        const raw = decl.kind === 'bool' ? '' : formatDomain(decl, specification.domains[name]);
        const readable = decl.kind === 'bool' ? '' : formatDomainDisplay(decl, specification.domains[name], presentation);
        const attrs = { id, 'aria-describedby': `${id}-help`, 'aria-invalid': !!issue && issue !== 'missing' };
        return (
          <div className="typed-field" key={name}>
            <label htmlFor={id}><code>{name}</code></label>
            {decl.kind === 'bool' ? (
              <select {...attrs} value={draft === undefined ? '' : String(draft)}
                onChange={event => set(event.target.value === '' ? undefined : event.target.value === 'true')}>
                <option value="">Choose…</option><option value="true">True</option><option value="false">False</option>
              </select>
            ) : (
              <input {...attrs} type="text" inputMode={decl.kind === 'decimal' ? 'decimal' : 'numeric'}
                value={typeof draft === 'string' ? draft : ''} onChange={event => set(event.target.value)} />
            )}
            <small id={`${id}-help`}>
              {decl.kind === 'bool' ? 'Boolean' : `${decl.kind} · ${raw}${readable !== raw ? ` (${readable})` : ''}`}
              {decl.kind === 'decimal' ? ` · ${decl.scale} decimal places` : ''}
              {issue ? ` · ${inputMessages[issue]}` : ''}
            </small>
          </div>
        );
      })}
    </fieldset>
  );
}

export function RequestNotice({ request, operation, onRetry }: {
  request: RequestState<unknown>; operation: string; onRetry?: () => void;
}) {
  if (request.status === 'loading') return <p aria-live="polite">{operation} in progress…</p>;
  if (request.status !== 'error') return null;
  const detail = request.error;
  const titles: Partial<Record<RequestError['error'], string>> = {
    missing_facts: 'Missing information', unsupported_specification: 'Unsupported specification',
    timeout: 'Request timed out', dependency_failure: 'Provider or dependency error',
    unresolved_specification: 'Unresolved specification',
    unavailable_dependency: 'Required dependency unavailable',
  };
  return (
    <div className="panel request-notice">
      <div role="alert">
        <strong>{titles[detail.error] ?? `${operation} failed`}</strong>
        <p>{detail.message}</p>
        {'mode' in detail && detail.mode ? <p>{modeLabel(detail.mode)}</p> : null}
        {'dependency' in detail && detail.dependency ? <p>Dependency: {detail.dependency}</p> : null}
        {'missing_facts' in detail && detail.missing_facts.length ? <ul>{detail.missing_facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul> : null}
        {'issues' in detail && detail.issues.length ? <ul>{detail.issues.map((issue, index) => <li key={index}>{issue.path}: {issue.message}</li>)}</ul> : null}
      </div>
      {onRetry ? <button className="case-button" type="button" onClick={onRetry}>Retry {operation.toLowerCase()}</button> : null}
    </div>
  );
}
