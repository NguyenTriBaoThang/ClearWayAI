import assert from 'node:assert/strict';

// Run through traffic-routing.mjs --language with a local simulation API.
export async function checkLanguages(page, key) {
  const root = 'http://127.0.0.1:3000';
  const header = page.locator('header .language-switch');
  const button = (name, scope = page) => scope.getByRole('button', { name, exact: true });
  const language = async (code) => {
    await page.locator('html[lang="' + code + '"] .language-switch [aria-pressed=true][lang="' + code + '"]').first().waitFor();
    assert.match(await page.title(), code === 'vi' ? /Bản sao số/ : /Digital Twin/);
  };
  await page.goto(root);
  await language('vi');
  await page.evaluate(() => localStorage.setItem('clearway.language', 'invalid'));
  await page.reload();
  await language('vi');
  await button('English', header).click();
  await page.reload();
  await language('en');
  await page.goto(root + '/settings');
  await language('en');
  await button('Tiếng Việt', page.locator('main')).click();
  for (const route of ['/', '/settings', '/experiments', '/simulation', '/advisories', '/cameras', '/dashboard', '/digital-twin', '/digital-twin?view=SINGLE', '/dispatch']) {
    await page.goto(root + route);
    await language('vi');
    const body = page.locator('main');
    const before = await body.innerText();
    for (const width of [320, 390, 1024]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(await header.evaluate(el => {
        const box = el.getBoundingClientRect();
        return box.left >= 0 && box.right <= innerWidth && box.height > 0;
      }), route + ' at ' + width);
    }
    await button('English', header).click();
    await language('en');
    assert.notEqual(await body.innerText(), before, route);
    await button('Tiếng Việt', header).click();
    await language('vi');
    await page.setViewportSize({ width: 1440, height: 960 });
  }
  await button('MÔ PHỎNG').click();
  await page.getByLabel('Khóa điều phối viên mô phỏng').fill(key);
  await button('English', header).click();
  assert.ok(await page.getByLabel('Demo operator key').inputValue() === key);
  await button('Tiếng Việt', header).click();
  await button('Điều xe').click();
  await button('Bắt đầu chặng mô phỏng').waitFor();
  const mission = page.locator('.dc-form > b');
  const id = await mission.innerText();
  assert.ok(id);
  const routeLink = await page.locator('.dc-form a[href^="/cameras#route="]').getAttribute('href');
  assert.match(routeLink, /^\/cameras#route=e_/);
  assert.ok(!routeLink.includes(id) && !routeLink.includes(key));
  assert.match(await page.locator('.dc-form').innerText(), /Chặng đến hiện trường/);
  await button('English', header).click();
  await button('Start simulated leg').waitFor();
  assert.equal(await mission.innerText(), id);
  await page.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {
      get() { throw new DOMException('Disabled', 'SecurityError'); },
    });
  });
  await page.goto(root + '/settings');
  await language('vi');
  await button('English', header).click();
  await language('en');
  await page.getByRole('heading', { name: 'Settings and diagnostics' }).waitFor();
  console.log('Vietnamese default, saved language, route switches, mobile controls and dispatch state passed.');
}
