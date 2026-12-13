import assert from 'node:assert/strict';
import { join } from 'node:path';

export async function checkDispatch(page, go, click, checkLayout, key) {
  const shot = async (name) => {
    if (process.env.DISPATCH_SHOTS)
      await page.screenshot({ path: join(process.env.DISPATCH_SHOTS, name + '.png') });
  };
  const action = async (name) => {
    await page.getByRole('button', { name, exact: true }).click({ timeout: 12000 });
  };
  const live = () => page.getByText(/WS · Live/).waitFor({ timeout: 10000 });
  const config = process.env.VITE_API_BASE_URL + '/api/v2/dispatch/console?*';
  let finish;
  const paused = new Promise((resolve) => {
    finish = resolve;
  });
  await page.route(config, async (route) => {
    await paused;
    await route.abort();
  });
  await page.addInitScript(() => {
    const Native = window.WebSocket;
    window.WebSocket = class extends Native {
      constructor(...args) {
        super(...args);
        if (this.url.includes('/ws/v2/dispatch/')) window.dispatchSocket = this;
      }
    };
  });
  await go('dispatch');
  await page.getByText(/Loading dispatch graph/).waitFor();
  finish();
  await page.getByRole('alert').waitFor();
  await page.unroute(config);
  await action('Retry');
  await page.getByText(/Independent camera sample/).waitFor();
  await checkLayout();
  await shot('observe');
  assert.equal(await page.getByText('Dispatch mission').count(), 0);
  await page.getByLabel('Show ROI overlay').uncheck();
  await action('REPLAY');
  await page.locator('.hcm-world canvas').waitFor();
  await action('SIMULATION');
  await page.getByText(/No mission selected/).waitFor();
  await action('Ben Thanh Hub');
  await action('Ly Thuong Kiet Scene');
  await action('Cho Ray Hospital Gate');
  await page.getByLabel('Demo vehicle').selectOption('AMB-115');
  await page.getByLabel('Demo operator key').fill(key);
  await action('Dispatch mission');
  await live();
  await page.getByText('UNKNOWN', { exact: true }).first().waitFor();
  await checkLayout();
  await shot('dispatch');
  await page.getByText('Mission timeline', { exact: true }).scrollIntoViewIfNeeded();
  await page.locator('.dc-events').scrollIntoViewIfNeeded();
  await shot('decisions');
  const mid = await page.locator('.dc-form > b').innerText();
  await page.evaluate(() => window.dispatchSocket.close());
  await page.getByText('WS · Stale').waitFor({ timeout: 4000 });
  await live();
  await action('Start simulated leg');
  await action('Simulate scene arrival');
  await action('Confirm pickup');
  await page.getByText('Route v2', { exact: true }).waitFor();
  await action('Start simulated leg');
  await action('Simulate hospital arrival');
  await page.getByText('Recovery', { exact: true }).first().waitFor();
  await action('Close mission');
  await page.getByText('New session').waitFor();
  await shot('closed');
  await action('New session');
  await page.getByLabel('Demo operator key').fill(key);
  await click('Resume by mission ID');
  await page.getByLabel('Mission ID').fill(mid);
  await action('Resume mission');
  await live();
  await action('New session');
  await page.getByLabel('Demo operator key').fill(key);
  await action('Dispatch mission');
  await live();
  await click('Review reroute');
  await page.getByLabel('Simulated GPS fix').selectOption('n_thd_nguyen_cu_trinh');
  await action('Check position');
  await page
    .getByText(/HOLD_SOFT_RESERVATION/)
    .first()
    .waitFor();
  await action('Check position');
  await action('Approve reroute');
  await page.getByText('Route v2', { exact: true }).waitFor();
  await action('Cancel mission');
  await page.getByLabel('Cancellation reason').fill('End browser exercise');
  await action('Confirm cancellation');
  await page.getByText('New session').waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await checkLayout();
  await page.locator('main').evaluate((el) => (el.scrollTop = 0));
  await shot('mobile');
  await page.setViewportSize({ width: 1366, height: 768 });
}
