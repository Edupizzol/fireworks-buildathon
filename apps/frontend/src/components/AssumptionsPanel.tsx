import type { Specification } from '../exploration/csl.ts';

type Props = {
  assumptions: Specification['assumptions'];
  notes?: readonly string[];
  limitations?: readonly string[];
};

export function AssumptionsPanel({ assumptions, notes, limitations }: Props) {
  return (
    <section className="panel" aria-labelledby="assumptions-heading">
      <div className="panel-heading">
        <div>
          <p className="panel-kicker">Context</p>
          <h2 id="assumptions-heading">Assumptions & notes</h2>
        </div>
        <span className="panel-meta">{assumptions.length} assumption{assumptions.length === 1 ? '' : 's'}</span>
      </div>

      {assumptions.length ? (
        <ul className="assumption-list">
          {assumptions.map(assumption => (
            <li key={assumption.id} className="assumption-item">
              <span className="assumption-meta">
                <span>{assumption.id}</span>
                <span className="origin-badge">{assumption.origin}</span>
              </span>
              <span>{assumption.text}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="empty-note">No shared assumptions are declared.</p>
      )}

      {limitations?.length ? (
        <>
          <h3 className="subheading">Limitations</h3>
          <ul className="note-list">
            {limitations.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        </>
      ) : null}

      {notes?.length ? (
        <>
          <h3 className="subheading">Oracle notes</h3>
          <ul className="note-list">
            {notes.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        </>
      ) : null}
    </section>
  );
}
