// Validate the actual Vite output under the Pages base path without a network.
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';

const dist = new URL('../dist/', import.meta.url);
const html = await readFile(new URL('index.html', dist), 'utf8');
const assets = Array.from(html.matchAll(/(?:src|href)="\/ClearWayAI\/(assets\/[^"]+)"/g), match => match[1]);
const contents = await Promise.all(assets.map(name => readFile(new URL(name, dist), 'utf8')));
const bundle = suffix => contents.filter((_, i) => assets[i].endsWith(suffix)).join('\n');
assert.ok(bundle('.css').includes('.doc-prose'), 'Missing documentation styles');
const source = await readFile(new URL('../src/data/docsContent.ts', import.meta.url), 'utf8');
const guides = Array.from(source.matchAll(/id: '(v2-[\w-]+)', file: '([^']+)'/g));
assert.ok(guides.length >= 14);
assert.equal(new Set(guides.map(([, id]) => id)).size, guides.length);
for (const [, id, file] of guides) {
  assert.ok(bundle('.js').includes(id), 'Missing guide ' + id);
  const md = await readFile(new URL('../../docs/v2/' + file, import.meta.url), 'utf8');
  assert.ok(bundle('.js').includes(md.split(/\r?\n/)[0]), 'Missing title of ' + file);
}
const files = await readdir(new URL('assets/', dist));
for (const image of ['pair', 'finish']) {
  assert.ok(files.some(name => name.startsWith(image + '-') && name.endsWith('.png')));
}
console.log('Verified', guides.length, 'V2 guides, screenshots and CSS.');
