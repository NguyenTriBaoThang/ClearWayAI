// Optional local browser integration. Use a production build, Chrome and Playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = fileURLToPath(new URL('../', import.meta.url));
const api = spawn('python', ['-m', 'uvicorn', 'apps.api.src.main:app', '--host', '127.0.0.1', '--port', '8000'], {
  windowsHide: true,
  cwd: fileURLToPath(new URL('../../../', import.meta.url)),
  env: { ...process.env, V2_CAMERA_INGESTION_ENABLED: 'false', CAMERA_POLICY_JSON: '{}',
    CAMERA_GRANTS_FILE: '', CLEARWAY_DEMO_OPERATOR_KEY: '', SIMULATION_ONLY: 'true', SAFETY_MODE: 'SIMULATION' },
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
  const errors = [], reads = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.protocol.startsWith('http') && !['localhost', '127.0.0.1'].includes(url.hostname)) return route.abort();
    if (url.pathname.endsWith('/observation')) reads.push(url.pathname);
    return route.continue();
  });
  const pane = page.getByRole('region', { name: 'Camera health' });
  const replay = page.getByAltText('Synthetic road replay frame');
  const open = async (path, width) => {
    await page.setViewportSize({ width, height: 960 });
    await page.goto('http://127.0.0.1:3000/' + path);
    if (path === 'dashboard') await page.locator('.camera-sources-panel summary').click();
    await replay.waitFor();
    await pane.getByText(/^Frame [0-9]+/).waitFor();
    const sample = page.getByRole('region', { name: 'Camera congestion' });
    const overlay = sample.getByRole('img', { name: 'Reviewed camera regions' });
    await overlay.waitFor();
    assert.match(await sample.innerText(), /Congestion UNKNOWN/);
    assert.match(await sample.innerText(), /Quality (USABLE|UNKNOWN)/);
    assert.doesNotMatch(await sample.innerText(), /Density|Stop-line flow|Queue|Speed|km\/h/);
    assert.ok(await sample.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    const toggle = sample.getByRole('checkbox', { name: 'Show ROI overlay' });
    await toggle.uncheck();
    assert.equal(await overlay.count(), 0);
    await toggle.check();
    await overlay.waitFor();
    if (process.env.CONGESTION_SHOTS) {
      await sample.screenshot({ path: process.env.CONGESTION_SHOTS + '/T90-' + path + '.png' });
    }
    assert.equal(await pane.locator('.source-row').count(), 3);
    assert.equal(await pane.getByText('BLOCKED', { exact: true }).count(), 2);
    const bounds = await pane.boundingBox();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width + 1);
    assert.ok(await pane.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    const before = reads.length;
    const updated = page.waitForResponse(res => res.url().endsWith('/api/v2/cameras'));
    await pane.getByRole('button', { name: 'Check status' }).click();
    await updated;
    assert.equal(reads.length, before);
    if (process.env.CAMERA_SHOTS) {
      await pane.screenshot({ path: process.env.CAMERA_SHOTS + '/T88-' + path + '.png' });
    }
    for (const suffix of ['0104', '0522']) {
      await pane.getByRole('button').filter({ hasText: 'CAM_ITS_HCMC_' + suffix }).click();
      await pane.getByText('BLOCKED_EXTERNAL', { exact: true }).waitFor();
      assert.equal(await replay.count(), 0);
    }
    await page.getByRole('button', { name: 'Open offline replay' }).click();
    await replay.waitFor();
    assert.ok(reads.length > before);
  };
  await open('dispatch', 1440);
  const forecast = page.getByRole('region', { name: 'Clearance forecast' });
  async function checkWindow(width) {
    await page.setViewportSize({ width, height: 960 });
    const values = forecast.locator('.dc-window-values b');
    await forecast.getByLabel('Target coverage').selectOption('90');
    await forecast.getByLabel('Gate hold / drain green').selectOption('24/34');
    await forecast.getByLabel('Scenario seed').selectOption('92031');
    await forecast.getByLabel('Scenario ETA').selectOption('5');
    await forecast.getByText('In 3.99 s', { exact: true }).waitFor();
    assert.match(await values.first().innerText(), /14.23–18.01 s/);
    await forecast.locator('summary').click();
    await forecast.getByText(/33 vehicles including 12 motorcycles/).waitFor();
    assert.ok(await forecast.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    if (process.env.WINDOW_SHOTS) {
      await forecast.screenshot({ path: process.env.WINDOW_SHOTS + '/T92-' + width + '.png' });
    }
    await forecast.locator('summary').click();
    await forecast.getByLabel('Target coverage').selectOption('95');
    await forecast.getByText('In 3.46 s', { exact: true }).waitFor();
    await forecast.getByLabel('Scenario ETA').selectOption('15');
    await forecast.getByText('Due now', { exact: true }).waitFor();
    await forecast.getByLabel('Gate hold / drain green').selectOption('0/16');
    await forecast.getByText(/exceeded 32 s/).waitFor();
    assert.equal(await values.count(), 0);
    await forecast.getByLabel('Scenario seed').selectOption('92036');
    await forecast.getByText(/outside the training range/).waitFor();
    assert.equal(await values.count(), 0);
  }
  await checkWindow(1440);
  await checkWindow(390);
  await open('dashboard', 390);
  // A stale response must hide even a previously usable preview and its metrics.
  await page.route('**/clearway-road-replay/observation?*', async route => {
    const response = await route.fetch();
    const frame = await response.json();
    await route.fulfill({ response, json: { ...frame, freshness: 'STALE' } });
  });
  await page.getByRole('button', { name: 'Refresh observation' }).click();
  const stale = page.getByRole('region', { name: 'Camera congestion' });
  await stale.getByText(/frame has expired/).waitFor();
  assert.match(await stale.innerText(), /Congestion UNKNOWN/);
  assert.equal(await stale.locator('dl, img').count(), 0);
  assert.ok(reads.every(path => path === '/api/v2/cameras/clearway-road-replay/observation'));
  assert.deepEqual(errors, []);
  console.log('Dispatch and Dashboard passed. Only the registered replay was sampled.');
} finally {
  await browser?.close();
  server?.httpServer.close();
  api.kill();
}
