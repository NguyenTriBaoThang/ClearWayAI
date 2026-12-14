// Run against the production build using Playwright and locally installed Chrome.
const { chromium } = require('playwright');
const { strict: assert } = require('node:assert');
const { join } = require('node:path');

async function check() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const registration = process.argv.includes('--registration');
    const observation = process.argv.includes('--observation');
    if (!registration && !observation) await page.addInitScript(() => localStorage.setItem('clearway.language', 'en'));
    const errors = [];
    page.on('pageerror', (e) => {
      errors.push(e.message);
      console.error(e.message);
    });
    page.on('console', (msg) => {
      if (msg.type() === 'error' && !msg.text().includes('Failed to load resource'))
        console.error(msg.text().slice(0, 280));
    });
    await page.route('**/*', (route) => {
      const { pathname, hostname } = new URL(route.request().url());
      if (
        hostname === 'localhost' &&
        (pathname === '/digital-twin' ||
          pathname === '/logo.jpg' ||
          pathname.startsWith('/assets/') ||
          pathname.startsWith('/twin/'))
      ) {
        return route.fulfill({
          path: join(__dirname, '../dist', pathname === '/digital-twin' ? 'index.html' : pathname),
        });
      }
      return route.abort();
    });
    await page.goto('http://localhost:5173/digital-twin');
    await page.locator('.hcm-world canvas').waitFor();
    await page.waitForSelector('.hcm-world canvas[data-detailed]');
    if (observation) {
      await require('./observation.cjs')(page);
      assert.deepEqual(errors, []);
      return;
    }
    const shot = async (name) => {
      if (process.env.TWIN_SHOTS)
        await page.screenshot({ path: join(process.env.TWIN_SHOTS, name + '.png') });
    };
    const measure = () => page.evaluate(async () => {
      const gl = document.querySelector('.hcm-world canvas').getContext('webgl2');
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      const times = [];
      let last = performance.now();
      while (times.length < 120) {
        await new Promise((resolve) => requestAnimationFrame(resolve));
        const t = performance.now();
        times.push(t - last);
        last = t;
      }
      return {
        canvas: [gl.drawingBufferWidth, gl.drawingBufferHeight],
        renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
        fps: 120000 / times.reduce((a, b) => a + b, 0),
        p95ms: times.sort((a, b) => a - b)[113],
        display: document.querySelector('.hcm-perf').innerText,
      };
    });
    if (registration) {
      const { writeFileSync } = require('node:fs');
      const folder = process.env.TWIN_SHOTS || join(__dirname, '../../../docs/v2/task-reports');
      const results = { recorded: new Date().toISOString(), mode: 'ISOLATED_SUMO', source: 'hcmc_dien_bien_phu_v1',
        browser: browser.version(), framesPerView: 120, samples: [] };
      const canvas = page.locator('.hcm-world canvas');
      const seek = seconds => page.locator('.hcm-timeline input').evaluate((input, time) => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, time);
        input.dispatchEvent(new Event('input', { bubbles: true }));
      }, seconds);
      await page.getByLabel('Tạm dừng SUMO').click();
      for (const [view, width, height, time] of [
        ['overview', 1920, 1080, 85], ['junction', 1280, 720, 121], ['chase', 1920, 1080, 111],
      ]) {
        await page.setViewportSize({width, height});
        if (view === 'junction') {
          await page.getByLabel('Tập trung vào nút giao').selectOption('411926607');
          const main = page.locator('[data-edge="408246393#3"] b');
          await seek(110);
          await page.waitForSelector('[data-edge="654858471"] [data-light=G]');
          assert.equal(await main.innerText(), 'Đỏ');
          await seek(118);
          await page.waitForSelector('[data-edge="654858471"] [data-light=r]');
          assert.equal(await main.innerText(), 'Đỏ');
        }
        if (view === 'chase') await page.getByText('Theo xe ưu tiên', {exact:true}).click();
        await seek(time);
        await page.locator('.hcm-timeline b').getByText(time.toFixed(1) + ' s').waitFor();
        if (view === 'junction') await page.waitForSelector('[data-edge="408246393#3"] [data-light=G]');
        await page.getByLabel('Phát SUMO', { exact: true }).click();
        await page.waitForTimeout(350);
        const sample = { view, width, height, ...await measure() };
        const detailed = Number(await canvas.getAttribute('data-detailed'));
        assert.ok(view === 'overview' ? detailed === 0 : detailed > 0);
        assert.ok(sample.fps > 0);
        assert.ok((await page.locator('.hcm-feed img').boundingBox()).width >= 220);
        assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
        assert.ok(await page.locator('.hcm-legend').innerText().then(s => s.includes('Đã xác nhận sẵn sàng')));
        assert.ok(await page.locator('.hcm-world').evaluate(world => {
          const bounds = world.getBoundingClientRect();
          return [...world.querySelectorAll('.hcm-pin:not([hidden]) > *')].every(pin => {
            const r = pin.getBoundingClientRect();
            return r.left >= bounds.left && r.right <= bounds.right && r.top >= bounds.top && r.bottom <= bounds.bottom;
          });
        }));
        await page.screenshot({ path: join(folder, 'T100-' + view + '.png') });
        await page.getByLabel('Tạm dừng SUMO').click();
        results.samples.push(sample);
        console.log(JSON.stringify(sample));
      }
      assert.deepEqual(errors, []);
      writeFileSync(join(folder, 'T100-fps.json'), JSON.stringify(results, null, 2) + '\n');
      return;
    }
    console.log(JSON.stringify(await measure()));
    await page.getByLabel('Pause SUMO').click();
    await shot('overview');
    await page.locator('.hcm-pin.camera button').click();
    await page.getByText(/ROI 01 · 408/).waitFor();
    assert.match(await page.locator('.hcm-feed span').innerText(), /1 vehicle/);
    await page.getByText('Play clip').click();
    await page.waitForFunction(() => document.querySelector('.hcm-feed span').innerText.includes('Unknown'));
    await page.getByText('Seed frame').click();
    await page.getByLabel('Focus on junction').selectOption('411926607');
    await page.locator('[data-pin=gate411926607] span').waitFor({ state: 'visible' });
    await shot('junction');
    await page.getByText('Chase EV').click();
    await page.waitForTimeout(500);
    await shot('chase');
    await page.getByText('Overview', { exact: true }).click();
    const rect = await page.locator('.hcm-world canvas').boundingBox();
    await page.mouse.move(rect.x + 100, rect.y + 100);
    await page.mouse.down();
    await page.mouse.move(rect.x + 200, rect.y + 160, { steps: 4 });
    await page.mouse.up();
    assert.equal(await page.getByText('Orbit', { exact: true }).getAttribute('aria-pressed'), 'true');
    await page.getByText('SINGLE VIEW', { exact: true }).click();
    await page.locator('main canvas').first().waitFor();
    assert.equal(await page.locator('.hcm-world').count(), 0);
    await page.locator('.hcm-tab').click();
    await page.locator('.hcm-world canvas').waitFor();
    assert.deepEqual(errors, []);
    console.log('Camera, replay, junction, chase and orbit passed');
  } finally {
    await browser.close();
  }
}
check().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
