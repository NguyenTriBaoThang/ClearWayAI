// Validate the actual Vite output under the Pages base path without a network.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const dist = new URL('../dist/', import.meta.url);
const html = await readFile(new URL('index.html', dist), 'utf8');
const assets = Array.from(html.matchAll(/(?:src|href)="\/ClearWayAI\/(assets\/[^"]+)"/g), match => match[1]);
const contents = await Promise.all(assets.map(name => readFile(new URL(name, dist), 'utf8')));
const bundle = suffix => contents.filter((_, i) => assets[i].endsWith(suffix)).join('\n');
assert.ok(bundle('.css').includes('.doc-prose'), 'Missing documentation styles');
for (const slug of ['v2-start', 'v2-api', 'v2-safety', 'v2-data', 'v2-demo', 'v2-release']) {
  assert.ok(bundle('.js').includes(slug), 'Missing guide ' + slug);
}
console.log('Verified six V2 guides and CSS in the built Pages assets.');
