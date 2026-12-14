// Run against the production build using Playwright and locally installed Chrome.
const { chromium } = require('playwright');
const { strict: assert } = require('node:assert');
const { join } = require('node:path');

async function check() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.addInitScript(() => localStorage.setItem('clearway.language', 'en'));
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
    await page.waitForFunction(() => document.querySelector('.hcm-perf')?.innerText.match(/[1-9]\d* draws/));
    const shot = async (name) => {
      if (process.env.TWIN_SHOTS)
        await page.screenshot({ path: join(process.env.TWIN_SHOTS, name + '.png') });
    };
    const stats = await page.evaluate(async () => {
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
        renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
        fps: 120000 / times.reduce((a, b) => a + b, 0),
        p95ms: times.sort((a, b) => a - b)[113],
        display: document.querySelector('.hcm-perf').innerText,
      };
    });
    console.log(JSON.stringify(stats));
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
