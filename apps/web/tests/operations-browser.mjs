// Chrome + Playwright smoke test for the local Vite and FastAPI services.
// Use a private, in-memory API on an OS-assigned port, with camera ingestion disabled.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
import { randomBytes } from 'node:crypto';
import { checkDispatch } from './dispatch-browser.mjs';
const operatorKey = randomBytes(32).toString('hex');
const { chromium } = createRequire(import.meta.url)('playwright');

const bootstrap = `
import socket
import uvicorn
from apps.api.src.main import app
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    print("API_PORT",sock.getsockname()[1],flush=True)
    uvicorn.Server(uvicorn.Config(app,log_level="warning")).run(sockets=[sock])
`;
const api = spawn('python', ['-c', bootstrap], {
  cwd: fileURLToPath(new URL('../../../', import.meta.url)),
  windowsHide: true,
  env: {
    ...process.env,
    V2_CAMERA_INGESTION_ENABLED: 'false',
    CLEARWAY_DEMO_OPERATOR_KEY: operatorKey,
    CAMERA_GRANTS_FILE: '',
    SAFETY_MODE: 'SIMULATION',
    SIMULATION_ONLY: 'true',
  },
  stdio: ['ignore', 'pipe', 'inherit'],
});
let web, browser;
try {
  process.env.VITE_API_BASE_URL = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('API did not start')), 45000);
    timer.unref();
    api.once('error', reject);
    api.once('exit', (code) => reject(new Error('API exited with ' + code)));
    let output = '';
    api.stdout.on('data', (data) => {
      output += data.toString();
      const match = output.match(/API_PORT (\d+)\s/);
      if (match) {
        clearTimeout(timer);
        resolve('http://127.0.0.1:' + match[1]);
      }
    });
  });
  for (let attempt = 0; attempt < 60; attempt++) {
    try {
      if ((await fetch(process.env.VITE_API_BASE_URL + '/health')).ok) break;
    } catch (error) {
      if (attempt === 59) throw error;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  web = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)),
    server: { host: '127.0.0.1', port: 5173, strictPort: true },
  });
  await web.listen();
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  await page.addInitScript(() => localStorage.setItem('clearway.language', 'en'));
  const errors = [];
  let streams = 0;
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('websocket', (ws) => {
    if (ws.url().includes('/ws/')) streams++;
  });
  page.on('response', (r) => {
    if (r.status() >= 400) errors.push(r.status() + ' ' + r.url());
  });
  const go = async (route) => {
    await page.goto('http://127.0.0.1:5173/' + route, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.locator('main').waitFor();
  };
  const click = (name) => page.getByText(name, { exact: true }).first().click();
  const checkLayout = async () => {
    const widths = await page.locator('main').evaluate((el) => [el.scrollWidth, el.clientWidth]);
    assert.equal(widths[0], widths[1], page.url() + ' has horizontal overflow');
    assert.deepEqual(await page.getByRole('alert').allTextContents(), []);
  };

  await checkDispatch(page, go, click, checkLayout, operatorKey);
  assert.deepEqual(errors, []);
  console.log('Dispatch modes, approval, resync, recovery and mobile checks passed.');
  if (!process.argv.includes('--dispatch-only')) await checkOperations();
  async function checkOperations() {
    await go('simulation');
    await page.getByLabel('Scenario').selectOption('normal_emergency');
    await click('New run');
    await page
      .getByText(/normal_emergency .*RUNNING/)
      .first()
      .waitFor();
    await page.getByText(/Stream .*CONNECTED/).waitFor();
    await click('Step');
    await page.getByText(/Last frame 1.0/).waitFor();
    await click('Play');
    await page.getByText(/Last frame 2.0/).waitFor();
    await click('Pause');
    await click('Stop');
    await page.locator('.work-row button').first().click();
    await page.getByLabel('Recorded frame').press('Home');
    await page.getByText(/Recorded frame 1 /).waitFor();
    assert.ok(await page.getByRole('button', { name: 'Step', exact: true }).isDisabled());

    const before = streams;
    await go('dashboard');
    await page.getByText(/WS ONLINE/).waitFor();
    await click('PAUSE');
    await click('Reset');
    await click('Step');
    await page.locator('.demo-controls').getByText('00:01').waitFor();
    await page.locator('.demo-controls select').selectOption('peak_congestion');
    await page.locator('.demo-controls').getByText('00:00').waitFor();
    await click('Inspector');
    await click('Ping API');
    await page.getByText(/API healthy/).waitFor();
    await page
      .locator('select')
      .filter({ has: page.locator('option[value="CAR-04"]') })
      .selectOption('CAR-04');
    const telemetry = page.waitForEvent('download');
    await page.getByTitle('Export Telemetry to JSON').click();
    const file = await telemetry;
    assert.equal(file.suggestedFilename(), 'telemetry-car-04.json');
    const profile = JSON.parse(await readFile(await file.path(), 'utf8'));
    assert.equal(profile.entity_id, 'CAR-04');
    assert.equal(profile.vehicle.id, profile.entity_id);
    assert.equal(profile.vehicle.timestamp, profile.simulation_time_s * 1000);
    await click('Track Camera');
    await page.getByText('CHASE CAR-04', { exact: true }).waitFor();
    await click('Mission Control');
    await click('Inject Simulated Spillback (INC-092)');
    await click('Remove Spillback Obstacle');
    await page.keyboard.press('Escape');
    await click('AI Audit');
    await page.getByText(/No decision audit records/).waitFor();
    await page.keyboard.press('Escape');
    await click('Camera sources & frame preview');
    // The dispatch console and the dashboard share a looping six-FPS replay.
    // A repeated image can be flagged as duplicate or stale until the next read.
    const sample = page.getByText(/Independent camera sample .*REPLAY/);
    await sample.waitFor();
    for (let i = 0; i < 3 && /DUPLICATE|STALE/.test(await sample.innerText()); i++) {
      await page.waitForTimeout(250);
      await click('Refresh observation');
      await sample.waitFor();
    }
    await page.getByText(/Independent camera sample .*REPLAY .*OK/).waitFor();
    assert.equal(streams - before, 1, 'Dashboard reconnected while rendering');
    await click('2D CORRIDOR MAP & TIMELINE');
    await click('HCMC routes');
    await page.getByLabel('Directed corridor and pickup zone').waitFor();
    await checkLayout();

    await go('experiments');
    await page.getByLabel('Discharge window').selectOption('short_drain');
    assert.equal(await page.locator('.work-table tbody tr').count(), 3);
    const download = page.waitForEvent('download');
    await click('Download selected pairs');
    assert.equal((await download).suggestedFilename(), 'gate-runs.json');
    if (process.env.SUMO_HOME) {
      await click('Compare baseline and V2 in SUMO');
      await page.locator('.shadow-columns').waitFor({ timeout: 60000 });
    }
    await checkLayout();
    await go('digital-twin');
    await page.locator('.hcm-world canvas').waitFor();
    await click('SINGLE VIEW');
    await page.locator('.legacy-scene canvas').waitFor();
    await click('SPLIT COMPARISON (B0 vs AI)');
    await click('SYNC CAMS: ON');
    await click('SYNC CAMS: OFF');
    assert.equal(await page.locator('.split-scenes canvas').count(), 2);

    await page.setViewportSize({ width: 375, height: 812 });
    await checkLayout();
    for (const route of ['', 'simulation', 'experiments', 'settings']) {
      await go(route);
      await page.getByText(/API online/).waitFor();
      await checkLayout();
    }
    await page.getByLabel('Default view').selectOption('CORRIDOR_2D');
    await page.getByLabel('Playback').selectOption('2');
    await click('Save preferences');
    await go('dashboard');
    await page.getByText('HCMC routes').waitFor();
    await checkLayout();
    await click('3D DIGITAL TWIN');
    await page.locator('.legacy-scene canvas').waitFor();
    await checkLayout();
    const top = await page.locator('.legacy-hud').boundingBox();
    const scene = await page.locator('.legacy-scene').boundingBox();
    assert.ok(scene.y >= top.y + top.height - 1, 'Mobile controls cover the scene');
    await page.route(process.env.VITE_API_BASE_URL + '/**', (route) => route.abort());
    await go('simulation');
    await page.getByRole('alert').waitFor();
    await click('New run');
    await page.getByRole('alert').waitFor();
    assert.equal(await page.locator('.work-row').count(), 0);
    await go('dashboard');
    await click('AI Audit');
    await page.getByText(/Audit API unavailable/).waitFor();
    await page.unroute(process.env.VITE_API_BASE_URL + '/**');
    await page.getByText(/No decision audit records/).waitFor();
    assert.deepEqual(errors, []);
    console.log('All seven routes passed desktop and mobile smoke checks.');
  }
} finally {
  api.kill();
  await browser?.close();
  await web?.close();
}
