// Smoke-test the same operator package via localhost and an offline file URL.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { once } from 'node:events';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { join } from 'node:path';
import { mkdir } from 'node:fs/promises';
const { chromium } = createRequire(import.meta.url)('playwright');
const server = spawn(process.execPath, [fileURLToPath(new URL('../demo.mjs', import.meta.url))], {
  env: { ...process.env, CLEARWAY_DEMO_PORT: '0' },
  windowsHide: true,
});
const folder = process.env.DEMO_SHOTS;
let browser;
try {
  const [message] = await once(server.stdout, 'data', { signal: AbortSignal.timeout(15000) });
  const address = message.toString().match(/http:\/\/127\.0\.0\.1:\d+\//)[0];
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(msg.text());
  });
  page.on('request', (r) => {
    if (!r.url().startsWith(address) && !r.url().startsWith('file:') && !r.url().startsWith('data:'))
      errors.push(r.url());
  });
  const ready = async () => {
    assert.deepEqual(errors, []);
    await page.locator('#player').waitFor({ timeout: 5000 });
    assert.equal(await page.locator('canvas').count(), 2);
  };
  await page.goto(address);
  await ready();
  await page.context().setOffline(true);
  const offline = process.env.DEMO_OFFLINE
    ? pathToFileURL(process.env.DEMO_OFFLINE)
    : new URL('../public/demo/index.html', import.meta.url);
  await page.goto(offline.href);
  await ready();
  const shot = async (name) => {
    if (!folder) return;
    await mkdir(folder, { recursive: true });
    await page.screenshot({ path: join(folder, name + '.png'), fullPage: true });
  };
  const jump = async (i) => page.selectOption('#jump', String(i));
  const layout = async () =>
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.click('#next');
  await page.click('#next');
  assert.match(await page.innerText('#density'), /UNKNOWN/);
  await page.click('#frame');
  assert.match(await page.innerText('#density'), /FREE/);
  assert.match(await page.innerText('#yolo'), /YOLO11s.*UNKNOWN/);
  assert.equal(await page.locator('#image svg rect').count(), 0);
  assert.match(await page.innerText('#eta'), /229,9.*129,4/);
  const position = await page.inputValue('#seek');
  await page.selectOption('#language', 'en');
  assert.equal(await page.getAttribute('html', 'lang'), 'en');
  assert.match(await page.innerText('#led'), /ESP32 EMULATOR/);
  assert.equal(await page.innerText('#title'), 'Checking the sample camera');
  assert.match(await page.innerText('#density'), /FREE/);
  assert.equal(await page.inputValue('#seek'), position);
  await page.selectOption('#language', 'vi');
  assert.ok(await page.locator('img').evaluate((el) => el.naturalWidth === 64));
  await page.click('#back');
  await page.click('#reset');
  await page.selectOption('#rate', '10');
  await page.click('#play');
  await page.waitForFunction(() => Number(document.querySelector('#seek').value) > 1);
  await page.click('#play');
  const frozen = await page.inputValue('#seek');
  await page.waitForTimeout(150);
  assert.equal(await page.inputValue('#seek'), frozen);
  await page.selectOption('#rate', '1');
  for (let i = 0; i < 15; i++) {
    await jump(i);
    await layout();
    assert.equal(await page.inputValue('#jump'), String(i));
    const [left,right] = await page.locator('canvas').evaluateAll(nodes =>
      nodes.map(n => ({tick:n.dataset.tick, signals:n.dataset.signals})));
    assert.equal(left.tick, right.tick);
    assert.equal(await page.getAttribute('#led', 'data-signals'), right.signals.slice(0,4).toUpperCase());
    if (i === 4) assert.match(await page.innerText('#gate'), /Đang hoãn/);
    if (i === 5) assert.match(await page.innerText('#advice'), /Có xe ưu tiên/);
    if (i === 6 || i === 7) assert.match(await page.innerText('#ready'), /READY/);
    if (i === 7) {
      assert.equal(left.signals[1], 'y');
      assert.equal(right.signals[1], 'G');
      assert.match(await page.innerText('#v2x'), /e_3t2_1.*e_3t2_2/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight));
      await shot('pair');
    }
    if (i === 8) assert.deepEqual(await page.locator('.state').allTextContents(), ['Đang tới B', 'Đã qua B']);
    if (i === 9) {
      assert.doesNotMatch(await page.innerText('#v2x'), /e_3t2_1/);
      assert.match(await page.innerText('#advice'), /hết hạn/);
      assert.deepEqual(await page.locator('.first').allTextContents(), ['—', '25 s']);
    }
    if (i === 11) assert.deepEqual(await page.locator('.second').allTextContents(), ['—', '63,5 s']);
  }
  assert.deepEqual(await page.locator('.first').allTextContents(), ['81,5 s', '25 s']);
  assert.deepEqual(await page.locator('.second').allTextContents(), ['105 s', '63,5 s']);
  assert.match(await page.innerText('#recovery'), /14,5 s/);
  await shot('finish');
  await page.click('#play');
  await page.click('#reset');
  assert.equal(await page.inputValue('#seek'), '0');
  await page.setViewportSize({ width: 390, height: 844 });
  await jump(6);
  await layout();
  await page.selectOption('#language', 'en');
  assert.match(await page.innerText('#ready'), /READY · Lane/);
  await layout();
  await page.selectOption('#language', 'vi');
  await shot('mobile');
  if (process.argv.includes('--play-through')) {
    await page.click('#reset');
    await page.selectOption('#rate', '10');
    await page.click('#play');
    await page.waitForFunction(() => document.getElementById('seek').value === '300', null, {
      timeout: 45000,
    });
    assert.match(await page.innerText('#play'), /Phát lại/);
    assert.deepEqual(await page.locator('.state').allTextContents(), ['Hết xe', 'Hết xe']);
  }
  assert.deepEqual(errors, []);
  console.log('Local host and offline file passed, including all chapters, controls and both viewports.');
} finally {
  server.kill();
  await browser?.close();
}
