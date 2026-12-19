import { useEffect, useRef, useState } from 'react';
import { Disclosure } from '../components/Disclosure.tsx';
import { createAnalysisClient } from '../exploration/api.ts';
import type { InputValues, Specification } from '../exploration/csl.ts';
import { formatInputs, formatValueWithUnit } from '../prototype/format.ts';
import type { Simulation } from './types.ts';

const client = createAnalysisClient();
const percentage = new Intl.NumberFormat('en', { style: 'percent', maximumFractionDigits: 2 });

export function ImpactPanel({ specification, onLoad }: {
  specification: Specification; onLoad: (inputs: InputValues) => void;
}) {
  const candidates = specification.interpretations;
  const [left, setLeft] = useState(candidates[0].id);
  const [right, setRight] = useState(candidates[1].id);
  const [seed, setSeed] = useState('42');
  const [report, setReport] = useState<Simulation>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const running = useRef<AbortController | null>(null);
  useEffect(() => () => running.current?.abort(), []);

  async function run() {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setBusy(true);
    setError('');
    setReport(undefined);
    try {
      const result = await client.simulate({ specification, interpretation_ids: [left, right], seed: Number(seed) }, controller.signal);
      setReport(result.simulation);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Simulation failed.');
    } finally {
      running.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function picker(label: string, id: string, select: (id: string) => void) {
    return <label className="typed-field">{label}
      <select value={id} disabled={busy} onChange={event => { select(event.target.value); setReport(undefined); setError(''); }}>
        {candidates.map((candidate, index) => <option key={candidate.id} value={candidate.id}>
          Interpretation {index + 1} · {Object.values(candidate.decisions).join(', ')}
        </option>)}
      </select>
    </label>;
  }

  return <section className="section panel impact" aria-labelledby="impact-title">
    <div className="panel-heading"><h2 id="impact-title">Sampled impact</h2></div>
    <p>Synthetic inputs only. Not a formal Z3 proof or a business forecast.</p>
    <p>Distribution: independent uniform draws over each declared input domain, with replacement.
      Rare differences may not appear in a sample.</p>
    <form className="workbench-actions" onSubmit={event => { event.preventDefault(); void run(); }}>
      {picker('Interpretation A', left, setLeft)}
      {picker('Interpretation B', right, setRight)}
      <label className="typed-field">Seed
        <input type="number" value={seed} min={0} max={4294967295} step={1} required disabled={busy}
          onChange={event => { setSeed(event.target.value); setReport(undefined); setError(''); }} />
      </label>
      <button className="case-button" type="submit" disabled={busy}>Simulate 1,000 inputs</button>
    </form>
    {busy ? <p role="status">Sampling inputs…</p> : null}
    {error ? <p role="alert">Simulation failed: {error}</p> : null}
    {report ? <ImpactResults report={report} specification={specification} onLoad={onLoad} /> : null}
  </section>;
}

function ImpactResults({ report, specification, onLoad }: {
  report: Simulation; specification: Specification; onLoad: (inputs: InputValues) => void;
}) {
  return <>
    <p role="status"><strong>{report.disagreement_count.toLocaleString('en')} of {report.sample_count.toLocaleString('en')} inputs disagree
      ({percentage.format(report.disagreement_count / report.sample_count)})</strong> · Seed {report.seed}</p>
    <meter aria-label="Share of sampled inputs that disagree" value={report.disagreement_count} max={report.sample_count} />
    <p>Numeric differences use B − A, in the declared units. Means are exact and include all sampled inputs.</p>
    <div className="table-scroll">
      <table className="results-table">
        <thead><tr><th scope="col">Observable</th><th scope="col">Disagreements</th><th scope="col">Observed impact</th></tr></thead>
        <tbody>{Object.entries(report.observables).map(([name, summary]) =>
          <tr key={name}><th scope="row">{name}</th><td>{summary.disagreements}</td><td>{summary.kind === 'bool'
            ? <>Flips: {summary.false_to_true} false → true; {summary.true_to_false} true → false</>
            : <>Total: {summary.signed_total} {summary.unit}<br />Mean: {summary.signed_mean} {summary.unit}<br />
              Largest absolute deviation: {summary.largest_absolute_deviation} {summary.unit}</>}</td></tr>,
        )}</tbody>
      </table>
    </div>
    {report.examples.length ? <Disclosure title="Sampled disagreements" hint={`First ${report.examples.length} distinct inputs`}>
      <ul>{report.examples.map(example => <li key={example.sample}>
        <p><strong>Draw {example.sample}:</strong> {formatInputs(specification, example.inputs) || 'No inputs'}</p>
        <ul>{example.differing_observables.map(name => <li key={name}>
          {name}: A = {formatValueWithUnit(example.outputs[0][name])} · B = {formatValueWithUnit(example.outputs[1][name])}
        </li>)}</ul>
        <button className="case-button" type="button" onClick={() => onLoad(example.inputs)}>Load sampled input</button>
      </li>)}</ul>
    </Disclosure> : <p>No disagreements observed. This does not establish equivalence.</p>}
  </>;
}
