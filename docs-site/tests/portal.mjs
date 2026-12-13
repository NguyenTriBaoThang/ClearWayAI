// Run against the actual Vite build with Chrome and Playwright available to Node.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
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
  await article.getByRole('heading', { name: 'Start ClearWay V2 locally' }).waitFor();
  if (process.env.DOCS_SHOT) await page.screenshot({ path: process.env.DOCS_SHOT });
  await article.getByText('API and state transitions').click();
  await page.waitForURL(home + '#v2-api');
  await article.locator('tbody tr').first().waitFor();
  assert.equal(await article.locator('tbody tr').count(), 27);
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
  await article.getByText('Phiếu nghiệm thu tại máy trình diễn').waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  console.log('Built portal passed desktop, history, API, search and mobile checks.');
} finally {
  await browser?.close();
  server.httpServer.close();
}
