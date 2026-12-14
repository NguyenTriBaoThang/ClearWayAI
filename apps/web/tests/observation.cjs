const assert = require('node:assert/strict');
const { join } = require('node:path');
const { camera: clip } = require('../public/twin/hcmc.json');
const grid = require('../src/features/digital-twin/observationGrid.json');

module.exports = async function checkObservation(page) {
  page.setDefaultTimeout(8000);
  const button = name => page.getByRole('button', { name, exact: true });
  const source = page.locator('.obs-picker select').first();
  const card = page.locator('.obs-card');
  const ghost = page.locator('[data-ghost]');
  const status = name => page.locator('.obs-card[data-status="' + name + '"]').waitFor();
  const screenshot = async name => page.screenshot({path:join(__dirname, '../../../docs/v2/task-reports/T101-' + name + '.png')});

  await button('Quan sát').click();
  await status('BLOCKED_DATA');
  await page.locator('[data-heat=known]').waitFor();
  assert.equal(await ghost.count(), 0);
  assert.match(await card.innerText(), /1.000 s/);
  await screenshot('aggregate');
  await source.selectOption('grid');
  await ghost.waitFor();
  const first = await ghost.getAttribute('data-ghost');
  assert.match(await card.innerText(), /RMSE 0.035 m/);
  await button('Phát video').click();
  await page.waitForFunction(() => document.querySelector('.obs-card time')?.innerText === '1.500 s');
  await button('Khung hình gốc').click();
  assert.notEqual(await ghost.getAttribute('data-ghost'), first);
  await button('Mô phỏng').click();
  await page.locator('.hcm-world canvas').waitFor({state:'hidden'});
  await screenshot('grid');
  await page.setViewportSize({width:390,height:844});
  await ghost.waitFor();
  assert.ok((await source.boundingBox()).y < (await card.boundingBox()).y);
  assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth &&
    document.querySelector('.obs-card').getBoundingClientRect().right <= innerWidth));
  await screenshot('mobile');
  await page.setViewportSize({width:1440,height:900});
  await button('Mô phỏng').click();
  await button('Quan sát').click();
  assert.equal(await card.count(),0);
  await button('Quan sát').click();

  // Only intercepted camera responses are used below. Never request a real frame.
  const cameras = ['SNAPSHOT','VIDEO'].map(source_type =>
    ({id:source_type, name:'Mock ' + source_type, source_type, allow_preview:true}));
  let occluded = false, counter = 0;
  await page.route('**/api/v2/cameras**', route => {
    const url = new URL(route.request().url());
    const send = json => route.fulfill({json, headers:{'access-control-allow-origin':'*'}});
    if (url.pathname.endsWith('/cameras')) return send(cameras);
    const id = url.pathname.split('/')[4];
    const frame = grid.frames[6];
    const clock = Date.now()/1000;
    const track = frame.ground.tracks[0];
    counter++;
    return send({source_id:id,source_type:id,mode:'AUTHORIZED_READ_ONLY',captured_at:new Date(clock*1000).toISOString(),
      status:'OK',freshness:'FRESH',fresh_for_s:id==='VIDEO'?0.7:10, retry_after_s:2,
      coverage:{geometry:clip.roi,roi_version:1,status:'METRIC',calibration_version:1},
      traffic_observation:{source_id:id,roi_version:1,counts:{car:1},occupancy_proxy:0.23,mean_confidence:0.83,
        quality:occluded?'UNKNOWN':'USABLE',quality_flags:occluded?['OCCLUDED']:[]},
      ground_layer:{...frame.ground,clock_s:clock,tracks:[{...track,id:id+'/session/1',
        times_s:track.times_s.map(t=>clock+(t-1))}]}});
  });
  await source.selectOption('api');
  const select = page.locator('.obs-picker select').nth(1);
  await select.selectOption('api/SNAPSHOT');
  await status('AGGREGATE_ONLY');
  assert.equal(await ghost.count(),0);
  assert.match(await card.innerText(),/83.0%/);
  await select.selectOption('api/VIDEO');
  await ghost.waitFor();
  await status('STALE');
  assert.equal(await ghost.count(),0);
  assert.doesNotMatch(await card.innerText(),/83.0%/);
  occluded = true;
  await status('OCCLUDED');
  assert.equal(await ghost.count(),0);
  assert.equal(counter,3);
  await button('Quan sát').click();
  console.log('Independent layers, ROI fallback, session reset, grid projection, mobile, snapshot, stale and occlusion passed.');
};
