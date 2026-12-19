import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createElement, type ComponentType } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer, type ViteDevServer } from 'vite';
import { witnessChoices } from '../prototype/divergence.ts';
import type { StaticExample, StaticFixtureData } from '../prototype/types.ts';

// Component tests render the real TSX through Vite's SSR loader; no extra test dependencies.
const root = fileURLToPath(new URL('../../', import.meta.url));
const data = JSON.parse(readFileSync(new URL('../fixtures/staticExamples.json', import.meta.url), 'utf8')) as StaticFixtureData;
const example = (id: string) => data.examples.find(item => item.id === id) as StaticExample;
let server: ViteDevServer;
let Explorer: ComponentType<Record<string, unknown>>;

before(async () => {
  server = await createServer({ root, configFile: false, logLevel: 'silent', appType: 'custom', server: { middlewareMode: true, hmr: false } });
  ({ DivergenceExplorer: Explorer } = await server.ssrLoadModule('/src/components/DivergenceExplorer.tsx'));
});
after(() => server.close());

function render(id: string, props: Record<string, unknown> = {}) {
  const item = example(id);
  return renderToStaticMarkup(createElement(Explorer, {
    specification: item.specification, choices: witnessChoices(item.report!), presentation: item.presentation, ...props,
  }));
}

const text = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/&gt;/g, '>').replace(/\s+/g, ' ');

test('highlights the first divergence in the callout, the inspector and the aligned step list', () => {
  const html = render('education');
  assert.match(text(html), /First difference: Outcome › left side/);
  assert.match(text(html), /Both readings agree on 2 earlier steps behind Outcome/);
  const selected = /<li[^>]*aria-selected="true"[^>]*>(.*?)<\/li>/.exec(html);
  assert.ok(selected, 'one step is selected');
  assert.match(selected[0], /is-first/);
  assert.match(selected[0], /aligned-step--value/);
  assert.match(text(selected[1]), /First difference/);
  assert.match(text(selected[1]), /7\.00 grade 4\. Use shared value 6\.96 grade 4\. Read input/);
  assert.match(text(html), /Different values · first difference/);
  assert.equal((html.match(/role="option"/g) ?? []).length, 6, 'only steps behind the difference by default');
  assert.equal((html.match(/is-first/g) ?? []).length, 2, 'inspector and row both mark the first difference');
});

test('renders synchronized rows for asymmetric traces of different lengths', () => {
  const item = example('checkout');
  const pairIndex = witnessChoices(item.report!).findIndex(choice => choice.pair.interpretation_ids.join() === 'additive_before,sequential_before');
  const html = render('checkout', { pairIndex });
  assert.match(text(html), /32 evaluated steps/);
  assert.match(text(html), /34 evaluated steps/);
  assert.match(html, /aligned-step--right-only/);
  assert.match(text(html), /not evaluated/);
  assert.match(text(html), /First difference: Member discount › if true › operand/);
  assert.match(text(html), /Step 11 of 32 · Read input/);
  assert.match(text(html), /Step 13 of 34 · Subtract/);
  assert.match(text(html), /\(var\(subtotal\) - ref\(base_discount\)\)/);
});

test('switches between the original and minimized witnesses', () => {
  const original = render('education', { version: 'original' });
  assert.match(original, /data-witness="original"/);
  assert.match(original, /aria-pressed="true"[^>]*>Original witness/);
  assert.match(text(original), /Grade 6\.96/);
  assert.doesNotMatch(text(original), /was 6\.96/);

  const minimized = render('education', { version: 'minimized' });
  assert.match(minimized, /data-witness="minimized"/);
  assert.match(text(minimized), /Grade 6\.99 was 6\.96/);
  assert.match(text(minimized), /Proven minimum/);
  assert.match(text(minimized), /6\.99 grade/);
});

test('omits the switch gracefully when no minimized witness exists', () => {
  const item = example('education');
  const [choice] = witnessChoices(item.report!);
  const html = renderToStaticMarkup(createElement(Explorer, {
    specification: item.specification, choices: [{ ...choice, minimized: undefined, minimalityProven: false }], version: 'minimized',
  }));
  assert.match(html, /data-witness="original"/);
  assert.doesNotMatch(html, /Proven minimum/);
  assert.match(text(html), /no minimized witness was reported/);
  // Without presentation metadata, raw CSL names are shown rather than invented labels.
  assert.match(text(html), /First difference: passed › left side/);
});

test('links decision evidence to the requirement selection', () => {
  const html = render('education', { selectedEvidenceId: 'rounding', onSelectEvidence: () => undefined });
  assert.match(text(html), /choose differently on Rounding timing \(Round before comparing vs Compare before rounding\)/);
  assert.match(html, /aria-pressed="true"[^>]*title="Highlight this wording in the requirement"[^>]*>.*?Grades are rounded to one decimal place/);
  assert.match(html, /aria-pressed="false"[^>]*title="Highlight this wording in the requirement"[^>]*>.*?Students pass with a minimum grade of 7\.0/);
});
