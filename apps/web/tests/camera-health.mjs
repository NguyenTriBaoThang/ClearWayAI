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
  page.setDefaultTimeout(16000);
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
  await open('dashboard', 390);
  assert.ok(reads.every(path => path === '/api/v2/cameras/clearway-road-replay/observation'));
  assert.deepEqual(errors, []);
  console.log('Dispatch and Dashboard passed. Only the registered replay was sampled.');
} finally {
  await browser?.close();
  server?.httpServer.close();
  api.kill();
}
