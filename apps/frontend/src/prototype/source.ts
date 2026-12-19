export type SourceSegment = Readonly<{
  text: string;
  evidenceIds: readonly string[];
}>;

function sameIds(left: readonly string[], right: readonly string[]): boolean {
  return left.length === right.length && left.every((id, index) => id === right[index]);
}

/**
 * Split source text into highlighted segments using CSL code-point offsets.
 * Handles Unicode code points, gaps and overlapping evidence spans.
 */
export function segmentSource(
  source: string,
  evidence: readonly Readonly<{ id: string; start: number; end: number }>[],
): SourceSegment[] {
  const characters = Array.from(source);
  const length = characters.length;
  const spans = evidence
    .map(item => ({ id: item.id, start: Math.max(0, Math.min(item.start, length)), end: Math.max(0, Math.min(item.end, length)) }))
    .filter(item => item.end > item.start);
  if (!spans.length) return [{ text: source, evidenceIds: [] }];

  const boundaries = new Set<number>([0, length]);
  for (const span of spans) {
    boundaries.add(span.start);
    boundaries.add(span.end);
  }
  const points = [...boundaries].sort((left, right) => left - right);
  const segments: SourceSegment[] = [];
  for (let index = 0; index < points.length - 1; index += 1) {
    const start = points[index];
    const end = points[index + 1];
    if (end <= start) continue;
    const evidenceIds = spans
      .filter(span => span.start <= start && span.end >= end)
      .map(span => span.id);
    const text = characters.slice(start, end).join('');
    const previous = segments.at(-1);
    if (previous && sameIds(previous.evidenceIds, evidenceIds)) {
      segments[segments.length - 1] = { text: previous.text + text, evidenceIds };
    } else {
      segments.push({ text, evidenceIds });
    }
  }
  return segments;
}

export function evidenceIndexMap(evidence: readonly Readonly<{ id: string }>[]): Map<string, number> {
  return new Map(evidence.map((item, index) => [item.id, index + 1]));
}
