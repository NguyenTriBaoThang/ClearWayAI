// Run after the production build. The replay requires neither API credentials nor a SUMO process.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = fileURLToPath(new URL('../', import.meta.url));
const host = '127.0.0.1';
const server = await preview({ root, preview: { host, port: 3014, strictPort: true } });
let browser;
try {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  await page.addInitScript(() => localStorage.setItem('clearway.language', 'en'));
  const errors = [];
  page.on('pageerror', err => errors.push(err.message));
  await page.route('**/*', route =>
    new URL(route.request().url()).origin === 'http://127.0.0.1:3014' ? route.continue() : route.abort());
  await page.goto('http://127.0.0.1:3014/experiments');
  const panel = page.getByRole('region', { name: 'Gate and drain replay' });
  const rows = panel.locator('tbody tr');
  await rows.first().waitFor();
  assert.equal(await rows.count(), 3);
  const href = await panel.getByRole('link').getAttribute('href');
  const data = await page.evaluate(url => fetch(url).then(r => r.json()), href);
  assert.equal(data.runs.length, 54);
  const shot = name => panel.screenshot({
    path: fileURLToPath(new URL('../../../docs/v2/task-reports/T94-' + name + '.png', import.meta.url)),
  });
  await shot('review');
  for (const profile of ['clear_exit', 'early_discharge', 'busy_exit']) {
    await panel.getByLabel('Exit profile').selectOption(profile);
    for (const band of ['narrow', 'wide']) {
      await panel.getByLabel('Arrival forecast').selectOption(band);
      for (const seed of [94, 95, 96]) {
        await panel.getByLabel('Seed').selectOption(String(seed));
        const expected = data.runs.filter(r => r.seed === seed && r.profile === profile && r.band === band);
        assert.deepEqual(await panel.locator('tbody td:nth-child(2)').allTextContents(),
          expected.map(r => r.measured.score.toFixed(2)));
      }
    }
  }
  await panel.locator('summary').click();
  assert.match(await panel.innerText(), /Rejected · downstream capacity/);
  await page.setViewportSize({ width: 390, height: 900 });
  assert.equal(await page.evaluate(() => document.querySelector('main').scrollWidth > document.querySelector('main').clientWidth), false);
  // The shell scrolls inside main. Expand only the height to capture the whole disclosure.
  await page.setViewportSize({ width: 390, height: 1800 });
  await panel.scrollIntoViewIfNeeded();
  await shot('mobile');
  assert.deepEqual(errors, []);
  console.log('18 matched comparisons, rejection log and mobile layout passed.');
} finally {
  await browser?.close();
  server.httpServer.close();
}
