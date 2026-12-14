import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

export async function checkWall(page) {
  page.setDefaultTimeout(20000);
  const url = 'http://127.0.0.1:3000/cameras';
  const button = name=>page.getByRole('button',{name,exact:true});
  const shot = name=>page.screenshot({path:fileURLToPath(new URL('../../../docs/v2/task-reports/T102-'+name+'.png',import.meta.url))});
  const reads = [];
  page.on('request', request=>{
    if (request.url().includes('/observation?')) reads.push(request.url());
  });
  await page.goto(url);
  const image = page.locator('.cw-tile img');
  await image.waitFor({timeout:55000});
  await page.waitForSelector('.cw-history rect, .cw-history table tbody tr',{state:'attached'});
  assert.equal(await page.locator('.cw-map button').count(),2);
  assert.equal(await page.locator('.cw-grid > *').count(),4);
  await page.getByLabel(/T101/).check();
  await page.locator('.cw-history rect').nth(3).waitFor();
  assert.match(await page.locator('.cw-tile-foot').first().innerText(), /3\.6%/);
  await shot('wall');
  await button('Ảnh không chú thích').click();
  assert.equal(await page.locator('.cw-image svg[role=img]').count(),0);
  await button('Có chú thích').click();
  await page.locator('.cw-image svg[role=img]').first().waitFor();
  await page.getByLabel('ROI',{exact:true}).uncheck();
  assert.equal(await page.locator('.cw-image polygon').count(),0);
  await page.getByLabel('ROI',{exact:true}).check();
  await button('Chỉnh vùng ROI').click();
  await page.getByLabel('X',{exact:true}).fill('3');
  await button('Kiểm tra và lưu nháp').click();
  await page.getByText('Xuất vùng đã chỉnh').waitFor();
  const href = await page.getByText('Xuất vùng đã chỉnh').getAttribute('href');
  assert.equal(JSON.parse(decodeURIComponent(href.split(',')[1])).road_surface[0][0],3);
  await shot('roi');
  await page.locator('.cw-map button').first().click();
  assert.match(await page.locator('.cw-detail a').getAttribute('href'), /^https:\/\/giaothong\./);
  await button('Xem bản phát lại mẫu').click();
  await button('1 ô').click();
  assert.equal(await page.locator('.cw-grid > *').count(),1);
  await button('9 ô').click();
  assert.equal(await page.locator('.cw-grid > *').count(),9);
  await page.getByLabel('Tuyến hoặc đoạn đường').selectOption('edge_west_to_a');
  await page.getByLabel('Hướng nhìn').selectOption('EB');
  await page.getByLabel('Độ mới').selectOption('REPLAY');
  assert.equal(await page.locator('.cw-tile').count(),1);
  await button('1 ô').click();
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.locator('main').evaluate(el=>el.scrollWidth<=el.clientWidth));
  await shot('mobile');
  await page.setViewportSize({width:1440,height:960});
  await page.locator('.cw-detail a[href*="digital-twin"]').click();
  await page.waitForSelector('.obs-card[data-status=BLOCKED_DATA]');
  assert.ok(reads.length && reads.every(s=>s.includes('/clearway-road-replay/')));
  console.log('T102 API replay, no restricted reads, ROI validation, layouts, direction, mobile and 3D focus passed.');

  // Isolated mock sources exercise errors and queue pressure without remote I/O.
  const sources = Array.from({length:9},(_,i)=>({id:'test_'+i,name:'Test '+i,source_type:'VIDEO',
    rights_status:'AUTHORIZED',allow_preview:true,health:{freshness:'UNKNOWN'},coverage_status:'UNKNOWN',
    registered_direction:'WB', registered_edge:i<3?'west':'east'}));
  const send = (route,json,status=200)=>route.fulfill({status,json,headers:{'access-control-allow-origin':'*'}});
  let active=0, peak=0;
  const seen = [];
  await page.route('**/api/v2/cameras**',async route=>{
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/cameras')) return send(route,sources);
    const id = path.split('/')[4];
    seen.push(id);
    peak=Math.max(peak,++active);
    await new Promise(resolve=>setTimeout(resolve,160));
    active--;
    if (id==='test_0') return send(route,{},403);
    if (id==='test_1') return send(route,{},429);
    if (id==='test_2') return send(route,{},503);
    return send(route,{source_id:id,source_type:'VIDEO',mode:'AUTHORIZED_READ_ONLY',status:'OK',
      captured_at:new Date().toISOString(),freshness:'FRESH',fresh_for_s:0.65,retry_after_s:5});
  });
  await page.goto(url+'#route=west');
  await page.waitForSelector('[data-state="403"]');
  assert.equal(await page.locator('.cw-tile').count(),3);
  await page.waitForSelector('[data-state="429"]');
  await page.waitForSelector('[data-state="OFFLINE"]');
  assert.equal(peak,2);
  await page.getByLabel('Tiết kiệm băng thông').check();
  peak=0;
  await button('9 ô').click();
  await button('Xóa bộ lọc').click();
  await page.waitForSelector('[data-state="STALE"]');
  await page.waitForFunction(()=>document.querySelectorAll('.cw-tile[data-state=STALE]').length===6);
  assert.equal(peak,1);
  assert.equal(new Set(seen).size,9);
  assert.equal(seen.length,9);
  console.log('T102 scoped route, 403, 429, offline, stale and backpressure passed.');
}
