// Optional local browser integration. Use a production build, Chrome and Playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { feederScenario } from './feeder-scenario.mjs';
import { randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = fileURLToPath(new URL('../', import.meta.url));
const key = randomBytes(32).toString('hex');
const api = spawn('python', ['-m', 'uvicorn', 'apps.api.src.main:app', '--host', '127.0.0.1', '--port', '8000'], {
  windowsHide: true,
  cwd: fileURLToPath(new URL('../../../', import.meta.url)),
  env: { ...process.env, V2_CAMERA_INGESTION_ENABLED: 'false', CAMERA_POLICY_JSON: '{}',
    CLEARWAY_DISPATCH_JOURNAL: ':memory:', CAMERA_GRANTS_FILE: '', CLEARWAY_DEMO_OPERATOR_KEY: key, SIMULATION_ONLY: 'true', SAFETY_MODE: 'SIMULATION' },
});
let browser, server;
try {
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('API startup timed out')), 60000);
    api.on('error', reject);
    api.on('exit', () => { clearTimeout(timer); reject(new Error('Local API exited. Check port 8000.')); });
    api.stderr.on('data', part => {
      if (part.toString().includes('Uvicorn running')) { clearTimeout(timer); resolve(); }
    });
  });
  server = await preview({ root, preview: { host: '127.0.0.1', port: 3000, strictPort: true } });
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
  await page.addInitScript(() => localStorage.setItem('clearway.language', 'en'));
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.protocol.startsWith('http') && !['localhost', '127.0.0.1'].includes(url.hostname)) return route.abort();
    return route.continue();
  });
  const shot = (loc, name) => loc.screenshot({
    path: fileURLToPath(new URL('../../../docs/v2/task-reports/T95-' + name + '.png', import.meta.url)),
  });
  await page.goto('http://127.0.0.1:3000/experiments');
  const panel = page.getByRole('region', { name: 'Feeder and diversion replay' });
  for (const seed of [95, 96, 97]) {
    await panel.getByLabel('Demand seed').selectOption(String(seed));
    for (const share of [0, 25, 50, 75, 100]) {
      await panel.getByRole('button', { name: share + '%', exact: true }).click();
      assert.match(await panel.innerText(), new RegExp((share / 25) + ' of 4 divert'));
    }
  }
  await panel.getByRole('button', { name: '50%', exact: true }).click();
  await shot(panel, 'replay');
  await page.setViewportSize({ width: 390, height: 880 });
  assert.equal(await page.evaluate(() => document.querySelector('main').scrollWidth > document.querySelector('main').clientWidth), false);
  await page.setViewportSize({ width: 1600, height: 1250 });
  await page.evaluate(() => localStorage.setItem('clearway.view', 'CORRIDOR_2D'));
  await page.goto('http://127.0.0.1:3000/dashboard');
  await page.getByRole('button', { name: 'HCMC routes' }).click();
  const graph = page.locator('.corridor-graph');
  await graph.getByLabel(/VMS zone/).selectOption('node_b');
  await graph.locator('svg').first().waitFor();
  const { submit, cancel } = await feederScenario(key);
  await submit(1);
  await graph.getByText(/Bypass · available/).waitFor({ timeout: 8000 });
  assert.equal(await graph.locator('[data-advisory-edge="e_hv_2"]').count(), 1);
  assert.equal(await graph.locator('[data-advisory-edge="e_conn_caothang_hv_rev"]').count(), 1);
  await shot(graph.locator('svg').first(), 'map');
  await submit(2);
  await graph.getByText(/Bypass · parallel full/).waitFor({ timeout: 6000 });
  assert.equal(await graph.locator('[data-advisory-edge="e_hv_2"]').count(), 0);
  await cancel();
  await graph.getByText(/No current advisory/).waitFor({ timeout: 3500 });
  assert.deepEqual(errors, []);
  console.log('15 diversion cases, mobile layout, signed feeder notice, overload and cancellation passed.');
} finally {
  await browser?.close();
  server?.httpServer.close();
  api.kill();
}
