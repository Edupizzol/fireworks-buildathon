import type { Pair } from '../exploration/api.ts';

type Tone = 'divergent' | 'equivalent' | 'unknown' | 'unsupported' | 'neutral' | 'danger';

const META: Record<Pair['status'], Readonly<{ symbol: string; label: string; tone: Tone }>> = {
  DIVERGENT: { symbol: '≠', label: 'Divergent', tone: 'divergent' },
  EQUIVALENT_WITHIN_DOMAIN: { symbol: '≡', label: 'Equivalent', tone: 'equivalent' },
  UNKNOWN: { symbol: '?', label: 'Unknown', tone: 'unknown' },
  UNSUPPORTED: { symbol: '⊘', label: 'Unsupported', tone: 'unsupported' },
  EMPTY_DOMAIN: { symbol: '∅', label: 'Empty domain', tone: 'neutral' },
  UNSAFE_EVALUATION: { symbol: '!', label: 'Unsafe evaluation', tone: 'danger' },
  REPLAY_FAILURE: { symbol: '↻', label: 'Replay failure', tone: 'danger' },
};

export function StatusBadge({ status, timedOut = false }: { status: Pair['status']; timedOut?: boolean }) {
  const meta = META[status];
  return (
    <span className={`status-badge status-badge--${meta.tone}`} data-status={status}>
      <span aria-hidden="true" className="status-badge__symbol">{meta.symbol}</span>
      <span>{meta.label}</span>
      {timedOut ? <span className="status-badge__detail">timed out</span> : null}
    </span>
  );
}
