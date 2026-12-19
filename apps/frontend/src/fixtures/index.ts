import raw from './staticExamples.json';
import type { StaticExample, StaticFixtureData } from '../prototype/types.ts';

export const fixtureData = raw as unknown as StaticFixtureData;
export const examples: readonly StaticExample[] = fixtureData.examples;

export function findExample(id: string): StaticExample {
  return examples.find(example => example.id === id) ?? examples[0];
}
