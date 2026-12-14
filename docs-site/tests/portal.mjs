// Run against the actual Vite build with Chrome and Playwright available to Node.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { readFile } from 'node:fs/promises';
import { preview } from 'vite';

const { chromium } = createRequire(import.meta.url)('playwright');
const server = await preview({
  root: fileURLToPath(new URL('../', import.meta.url)),
  preview: { host: '127.0.0.1', port: 0 },
});
let browser;
try {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('response', response => {
    if (response.status() >= 400) errors.push(response.url());
  });
  const home = 'http://127.0.0.1:' + server.httpServer.address().port + '/ClearWayAI/';
  await page.goto(home);
  const article = page.locator('article');
  await article.getByRole('heading', { name: 'ClearWay AI trong mô phỏng' }).waitFor();
  await article.locator('img').evaluate(img => img.decode());
  if (process.env.DOCS_SHOT) await page.screenshot({ path: process.env.DOCS_SHOT });
  await page.keyboard.press('Control+k');
  await page.getByRole('textbox').fill('dieu kien phat hanh');
  await page.locator('button strong').filter({ hasText: /^Điều kiện phát hành$/ }).click();
  await page.waitForURL(home + '#v2-readiness');
  await page.goBack();
  await article.getByText('English guide').click();
  await article.getByRole('heading', { name: 'Start ClearWay V2 locally' }).waitFor();
  await article.getByText('API and state transitions').click();
  await page.waitForURL(home + '#v2-api');
  await article.locator('tbody tr').first().waitFor();
  const api = await readFile(new URL('../../docs/v2/api.md', import.meta.url), 'utf8');
  const routes = api.match(/^\| (?:GET|POST|DELETE|PATCH|PUT) /gm);
  assert.equal(await article.locator('table').first().locator('tbody tr').count(), routes.length);
  assert.match(await article.innerText(), /confirm-patient-pickup/);
  await page.goBack();
  await article.getByRole('heading', { name: 'Start ClearWay V2 locally' }).waitFor();
  await page.keyboard.press('Control+k');
  await page.getByRole('textbox').fill('BLOCKED_EXTERNAL');
  await page.locator('strong').filter({ hasText: 'Data and model cards' }).first().click();
  await page.waitForURL(home + '#v2-data');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByTitle('Toggle Navigation').click();
  await page.locator('aside').getByText('Demo 5 phút').click();
  await article.getByText('Phiếu kiểm tra').waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const source = await readFile(new URL('../src/data/docsContent.ts', import.meta.url), 'utf8');
  const guides = [...source.matchAll(/id: '(v2-[\w-]+)', file: '([^']+)'/g)];
  for (const [, id, file] of guides) {
    const markdown = await readFile(new URL('../../docs/v2/' + file, import.meta.url), 'utf8');
    await page.goto(home + '#' + id);
    const title = markdown.split(/\r?\n/)[0].replace(/^# /, '');
    await article.getByRole('heading', { name: title, exact: true }).waitFor();
    const images = article.locator('img');
    assert.equal(await images.count(), (markdown.match(/^!\[/gm) ?? []).length, file);
    await images.evaluateAll(nodes => Promise.all(nodes.map(img => img.decode())));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), file);
  }
  assert.deepEqual(errors, []);
  console.log('Built portal passed desktop, history, API, search and mobile checks.');
} finally {
  await browser?.close();
  server.httpServer.close();
}
