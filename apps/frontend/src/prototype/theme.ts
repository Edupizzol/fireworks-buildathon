import type { CSSProperties } from 'react';

export const interpretationAccents = ['#7cc8f8', '#f2a4b8', '#b9a8ff', '#8fd6a8'] as const;

export function accentForIndex(index: number): string {
  return interpretationAccents[index % interpretationAccents.length];
}

export function accentStyle(index: number): CSSProperties {
  return { '--id-accent': accentForIndex(index) } as CSSProperties;
}
