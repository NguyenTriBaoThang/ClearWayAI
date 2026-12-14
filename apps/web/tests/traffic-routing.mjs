// Optional local browser integration. Use a production build, Chrome and Playwright.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { once } from 'node:events';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';
import { checkLanguages } from './language.mjs';
import { checkCitizen } from './citizen.mjs';
import { checkWall } from './camera-wall.mjs';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = fileURLToPath(new URL('../', import.meta.url));
const key = randomBytes(32).toString('hex');
const scratch = await mkdtemp(join(tmpdir(), 'clearway-browser-'));
const qa = process.argv.includes('--qa');
const output = fileURLToPath(new URL('../../../.clearway/t106', import.meta.url));
let browser, server, api, page;
if (qa) {
  await mkdir(output, { recursive: true });
  // A failed attempt must never inherit a successful journey or process sample.
  for (const name of ['journey.json', 'browser.json', 'process.json', 'failed.png']) {
    await rm(join(output, name), { force: true });
  }
}

async function startApi() {
  api = spawn('python', ['-m', 'uvicorn', 'apps.api.src.main:app', '--host', '127.0.0.1', '--port', '8000'], {
    windowsHide: true,
    cwd: fileURLToPath(new URL('../../../', import.meta.url)),
    env: { ...process.env, V2_CAMERA_INGESTION_ENABLED: 'false', CAMERA_POLICY_JSON: '{}',
      CLEARWAY_SHADOW_APPROVAL_FILE: '', CLEARWAY_SHADOW_OPERATOR_KEY: '',
      CLEARWAY_DISPATCH_JOURNAL: process.argv.includes('--wall') ? ':memory:' : join(scratch, 'dispatch.sqlite3'),
      CAMERA_GRANTS_FILE: '', CLEARWAY_DEMO_OPERATOR_KEY: key, SIMULATION_ONLY: 'true', SAFETY_MODE: 'SIMULATION' },
  });
  api.stdout.resume();
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('API startup timed out')), 60000);
    api.on('error', reject);
    api.on('exit', () => { clearTimeout(timer); reject(new Error('Local API exited. Check port 8000.')); });
    api.stderr.on('data', part => {
      if (part.toString().includes('Uvicorn running')) { clearTimeout(timer); resolve(); }
    });
  });
}

async function stopApi() {
  if (!api?.pid || api.exitCode !== null || api.signalCode !== null) return;
  const closed = once(api, 'exit');
  api.kill();
  await closed;
}

try {
  await startApi();
  server = await preview({ root, preview: { host: '127.0.0.1', port: 3000, strictPort: true } });
  browser = await chromium.launch({ channel: process.env.CLEARWAY_BROWSER || 'chrome', headless: true });
  page = await browser.newPage({ viewport: { width: 1440, height: 960 }, serviceWorkers: 'block' });
  page.setDefaultTimeout(45000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.protocol.startsWith('http') && !['localhost', '127.0.0.1'].includes(url.hostname)) return route.abort();
    return route.continue();
  });
  if (qa) {
    const { dashboard } = await import('./system-qa.mjs');
    const audit = await dashboard(page, output, api.pid);
    await writeFile(join(output, 'browser.json'), JSON.stringify(audit, null, 2) + '\n');
    await checkRouting(page);
    assert.deepEqual(errors, []);
    const journey = {
      multiEV: true, reroute: true, scene: true, hospital: true,
      recovery: true, cancelled: true, errors,
    };
    await writeFile(join(output, 'journey.json'), JSON.stringify(journey, null, 2) + '\n');
  }
  else if (process.argv.includes('--language')) await checkLanguages(page, key);
  else if (process.argv.includes('--wall')) await checkWall(page);
  else if (process.argv.includes('--citizen')) await checkCitizen(page, key);
  else if (process.argv.includes('--recovery')) await checkRecovery(page);
  else await checkRouting(page);
  assert.deepEqual(errors, []);
} catch (error) {
  if (qa && page && !page.isClosed()) {
    await page.screenshot({path:join(output,'failed.png'),mask:[page.locator('input')],timeout:15000}).catch(()=>{});
  }
  throw error;
} finally {
  await browser?.close();
  server?.httpServer.close();
  await stopApi();
  // Windows can hold the journal briefly after the API process exits.
  await rm(scratch, { recursive: true, force: true, maxRetries: 6, retryDelay: 200 });
}

async function checkRecovery(page) {
  const click = name => page.getByRole('button', { name, exact: true }).click();
  async function login() {
    await page.goto('http://127.0.0.1:3000/dispatch');
    await click('MÔ PHỎNG');
    await page.getByLabel('Khóa điều phối viên mô phỏng').fill(key);
  }
  await login();
  await click('Điều xe');
  const mission = page.locator('.dc-form > b');
  const id = await mission.innerText();
  await page.goto('about:blank');
  await stopApi();
  await startApi();
  await login();
  await page.getByText('Tiếp tục bằng mã nhiệm vụ', { exact: true }).click();
  await page.getByLabel('Mã nhiệm vụ', { exact: true }).fill(id);
  await click('Tiếp tục nhiệm vụ');
  assert.equal(await mission.innerText(), id);
  const start = page.getByRole('button', { name: 'Bắt đầu chặng mô phỏng' });
  await page.locator('.dc-form').getByText(/Tạm ngừng ưu tiên/).waitFor();
  assert.ok(await start.isDisabled());
  await page.locator('.dc-form').screenshot({
    path: fileURLToPath(new URL('../../../docs/v2/task-reports/T98-recovery.png', import.meta.url)),
  });
  await click('Kiểm tra vị trí');
  await start.click();
  await page.locator('.dc-form').getByText(/ĐANG ĐI QUA|ĐANG DI CHUYỂN/i).first().waitFor();
  assert.equal(await mission.innerText(), id);
  console.log('T98 recovered the original mission in Chrome and required fresh GPS before departure.');
}

async function checkRouting(page) {
  await page.addInitScript(() => localStorage.setItem('clearway.language', 'en'));
  const click = name => page.getByRole('button', { name, exact: true }).click();
  await page.goto('http://127.0.0.1:3000/dispatch');
  await click('SIMULATION');
  const arbitration = qa || process.argv.includes('--arbitration');
  if (arbitration) {
    await click('Multi-vehicle arbitration');
    await page.setViewportSize({ width: 1440, height: 1200 });
    const batch = page.locator('.dc-batch');
    await batch.getByLabel('Tier').nth(1).selectOption('1');
    await batch.getByLabel('Tier').nth(2).selectOption('3');
    await batch.getByLabel('Demo operator key').fill(key);
    await click('Review schedule');
    await batch.getByText('awaiting approval').waitFor();
    assert.equal(await batch.locator('.arb-slot').count(), 3);
    assert.match(await batch.innerText(), /shared segments/);
    assert.doesNotMatch(await batch.innerText(), /\bREADY\b/i);
    await click('Approve and run SUMO');
    await batch.getByText('completed', { exact: true }).waitFor();
    assert.match(await batch.innerText(), /verified signal steps/);
    assert.equal(await batch.locator('.arb-slot').filter({hasText:'Delay'}).count(), 3);
    if (!qa) await batch.screenshot({
      path: fileURLToPath(new URL('../../../docs/v2/task-reports/T97-arbitration.png',import.meta.url)),
    });
    await page.setViewportSize({width:390,height:870});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    await page.setViewportSize({width:390,height:1300});
    await batch.locator('section').last().evaluate(el=>el.scrollIntoView({block:'center'}));
    if (!qa) await batch.locator('section').last().screenshot({
      path: fileURLToPath(new URL('../../../docs/v2/task-reports/T97-mobile.png',import.meta.url)),
    });
    await batch.getByLabel(/Maximum wait/).fill('5');
    await click('Review schedule');
    await batch.getByText('blocked', {exact:true}).waitFor();
    assert.equal(await batch.getByText('Approve and run SUMO').count(),0);
    await batch.getByLabel('Cancel request').first().check();
    await batch.getByLabel('TTL (s)').last().fill('0');
    await click('Review schedule');
    await batch.getByText('awaiting approval').waitFor();
    assert.equal(await batch.locator('.arb-slot').count(),1);
    await click('Single mission');
    await page.setViewportSize({width:1440,height:960});
    console.log('T97 signed approval, SUMO metrics, wait veto, cancellation and expiry passed.');
  }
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
  const scene = qa || process.argv.includes('--scene');
  if (!scene && !arbitration) await panel.screenshot({path:fileURLToPath(new URL('../../../docs/v2/task-reports/T93-review.png',import.meta.url))});
  await click('Approve reroute');
  await page.getByText('Route v2',{exact:true}).waitFor();
  if (scene) {
    await page.setViewportSize({ width: 1440, height: 1200 });
    await click('Start simulated leg');
    await click('Simulate scene arrival');
    await click('Simulate hospital unavailable');
    await page.getByText(/Unavailable. Select a replacement/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Confirm pickup' }).isDisabled(), true);
    await page.setViewportSize({width:390,height:870});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    await page.setViewportSize({ width: 1440, height: 1200 });
    await page.getByLabel('Mock hospital location').selectOption('n_3t2_ltk');
    if (!qa) await page.locator('.dc-grid').first().screenshot({
      path: fileURLToPath(new URL('../../../docs/v2/task-reports/T96-scene.png',import.meta.url)),
    });
    await click('Confirm destination');
    await click('Confirm pickup');
    await page.getByText('Route v3',{exact:true}).waitFor();
    await click('Start simulated leg');
    await click('Simulate hospital arrival');
    await page.getByText('Recovery', { exact: true }).first().waitFor();
    await click('Close mission');
    await page.getByText('New session').waitFor();
    const summary = page.locator('.dc-scene');
    assert.match(await summary.innerText(), /Pickup ·/);
    assert.match(await summary.innerText(), /Reroutes · 1/);
    await summary.screenshot({
      path: qa ? join(output,'legs.png') : fileURLToPath(new URL('../../../docs/v2/task-reports/T96-legs.png',import.meta.url)),
    });
    await click('New session');
    await page.getByLabel('Demo operator key').fill(key);
    await click('Dispatch mission');
    await click('Start simulated leg');
    await click('Cancel mission');
    await page.getByLabel(/Cancellation reason/).fill('End exercise');
    await click('Confirm cancellation');
    await page.getByText('New session').waitFor();
    console.log('T96 hospital hold, replacement, two legs, closure and cancellation passed.');
  }
  await page.setViewportSize({width:390,height:870});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  console.log('T93 signed check, review, approval and mobile layout passed.');
}
