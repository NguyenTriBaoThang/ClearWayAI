// Optional local browser integration. Use a production build, Chrome and Playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash, createHmac, randomBytes } from 'node:crypto';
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
  const apiRoot = 'http://127.0.0.1:8000';
  const base = '/api/v2/dispatch';
  const config = await (await fetch(apiRoot + base + '/console?mode=SIMULATION')).json();
  async function post(suffix, payload) {
    const path = base + '/missions' + suffix;
    const body = JSON.stringify(payload);
    const stamp = String(Math.floor(Date.now() / 1000));
    const nonce = randomBytes(16).toString('hex');
    const hash = createHash('sha256').update(body).digest('hex');
    const mac = createHmac('sha256', key).update(JSON.stringify(
      [config.instance_id, 'POST', path, hash, stamp, nonce, ''])).digest('hex');
    const response = await fetch(apiRoot + path, { method: 'POST', body, headers: {
      'Content-Type': 'application/json', 'x-dispatch-time': stamp,
      'x-dispatch-nonce': nonce, 'x-dispatch-signature': mac,
    } });
    if (!response.ok) throw Error(await response.text());
    return response.json();
  }
  const mission = await post('', { origin: { lat: 10.776889, lon: 106.700806 },
    scene: { lat: 10.762622, lon: 106.660172 } });
  const id = '/' + mission.mission_id;
  const [[x, y], [u, v]] = config.edges.e_3t2_1;
  const gps = await post(id + '/gps', { lon: x + .82 * (u - x), lat: y + .82 * (v - y), speed_kmh: 40 });
  const now = gps.plan.as_of;
  const load = { observed_at: now, queued: 3, stock: 5, arrivals_upper: 4, storage: 20,
    exit_open: true, emergency_access_clear: true };
  const submit = seq => post(id + '/plan', {
    route_id: mission.plan.route_id, route_version: mission.plan.route_version, event_seq: seq,
    source: 'SUMO', transition_s: 6, buffer_s: 3,
    edges: { e_3t2_1: { history: [{ timestamp: now, queue_length_m: 25 }],
      travel_time: { observed_at: now, seconds: 114, uncertainty_s: 2 } } },
    feeder_studies: { e_3t2_1: { approach: 'e_hv_1', feeder: 'e_conn_caothang_hv_rev',
      parallel: ['e_hv_2'], destination: 'n_choray', diversion_upper: 4, oldest_wait_s: 5,
      service_vps_lower: .5, loads: { e_conn_caothang_hv_rev: load, e_hv_2: {
        ...load, stock: seq === 1 ? 5 : 14 } } } },
  });
  await submit(1);
  await graph.getByText(/Bypass · available/).waitFor({ timeout: 8000 });
  assert.equal(await graph.locator('[data-advisory-edge="e_hv_2"]').count(), 1);
  assert.equal(await graph.locator('[data-advisory-edge="e_conn_caothang_hv_rev"]').count(), 1);
  await shot(graph.locator('svg').first(), 'map');
  await submit(2);
  await graph.getByText(/Bypass · parallel full/).waitFor({ timeout: 6000 });
  assert.equal(await graph.locator('[data-advisory-edge="e_hv_2"]').count(), 0);
  await post(id + '/cancel', {});
  await graph.getByText(/No current advisory/).waitFor({ timeout: 3500 });
  assert.deepEqual(errors, []);
  console.log('15 diversion cases, mobile layout, signed feeder notice, overload and cancellation passed.');
} finally {
  await browser?.close();
  server?.httpServer.close();
  api.kill();
}
