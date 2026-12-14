// Optional local browser integration. Use a production build, Chrome and Playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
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
    CAMERA_GRANTS_FILE: '', CLEARWAY_DEMO_OPERATOR_KEY: key, SIMULATION_ONLY: 'true', SAFETY_MODE: 'SIMULATION' },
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
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.protocol.startsWith('http') && !['localhost', '127.0.0.1'].includes(url.hostname)) return route.abort();
    return route.continue();
  });
  const click = name => page.getByRole('button', { name, exact: true }).click();
  await page.goto('http://127.0.0.1:3000/dispatch');
  await click('SIMULATION');
  await page.getByLabel('Demo operator key').fill(key);
  await click('Dispatch mission');
  await page.getByText('Review reroute', {exact:true}).click();
  const panel = page.locator('details').filter({hasText:'Review reroute'});
  await panel.getByLabel(/Simulated traffic/).selectOption('slow');
  await click('Check position');
  await panel.getByText('Proposed ETA', {exact:false}).waitFor();
  assert.equal(await panel.getByText('Approve reroute').count(), 0);
  await click('Check position');
  await panel.getByText('Approve reroute').waitFor();
  assert.match(await panel.innerText(), /e_thd_1/);
  assert.match(await panel.innerText(), /Current ETA/);
  await panel.screenshot({path:fileURLToPath(new URL('../../../docs/v2/task-reports/T93-review.png',import.meta.url))});
  await click('Approve reroute');
  await page.getByText('Route v2',{exact:true}).waitFor();
  await page.setViewportSize({width:390,height:870});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  assert.deepEqual(errors, []);
  console.log('T93 signed check, review, approval and mobile layout passed.');
} finally {
  await browser?.close();
  server?.httpServer.close();
  api.kill();
}
