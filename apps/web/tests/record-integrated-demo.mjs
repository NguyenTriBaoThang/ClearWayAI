// Record a full offline presentation from the production player, at 1x.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright');
const folder = fileURLToPath(new URL('../../../.clearway/t107/', import.meta.url));
await mkdir(folder, { recursive: true });
const size = {width:1600, height:900};
const browser = await chromium.launch({channel:'chrome', headless:true});
const preview = process.argv.includes('--preview');
const errors = [];
try {
  const context = await browser.newContext({viewport:size, offline:true, serviceWorkers:'block',
    recordVideo:preview ? undefined : {dir:folder, size}});
  const page = await context.newPage();
  const opened = performance.now();
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', r => {
    if (!/^(file|data):/.test(r.url())) errors.push('Unexpected remote request');
  });
  await page.goto(new URL('../public/demo/index.html', import.meta.url).href);
  await page.locator('#player').waitFor({timeout:10000});
  assert.equal(await page.inputValue('#rate'), '1');
  const phases = await page.locator('#jump option').count();
  if (preview) {
    for (let i=0;i<phases;i++) {
      await page.selectOption('#jump', String(i));
      if (i===7) await page.screenshot({path:join(folder,'preview.png')});
      const height = await page.evaluate(()=>document.documentElement.scrollHeight);
      assert.ok(height<=size.height, 'Clipped chapter '+i+' height '+height);
    }
  } else {
    const video = page.video();
    const started = new Date().toISOString();
    await page.click('#play');
    const offset = (performance.now()-opened)/1000;
    const samples = [];
    for (let i=0;i<phases;i++) {
      await page.waitForFunction(i=>Number(document.querySelector('#jump').value)===i,i,{timeout:45000});
      const sample = await page.evaluate(()=>{
        const read = id => document.getElementById(id);
        const [left,right]=document.querySelectorAll('canvas');
        return {elapsed:read('elapsed').textContent, chapter:read('title').textContent,
          clock:read('sim').textContent, left:left.dataset.tick, right:right.dataset.tick,
          signals:right.dataset.signals, led:read('led').dataset.signals,
          height:document.documentElement.scrollHeight};
      });
      assert.equal(sample.left,sample.right);
      assert.equal(sample.signals.slice(0,4).toUpperCase(),sample.led);
      assert.ok(sample.height<=size.height);
      samples.push(sample);
      console.log(sample.elapsed,sample.chapter);
      if ([7,14].includes(i)) await page.screenshot({path:join(folder,'chapter-'+i+'.png')});
    }
    await page.waitForFunction(()=>document.querySelector('#play').innerText.includes('Phát lại'));
    assert.deepEqual(await page.locator('.state').allTextContents(),['Hết xe','Hết xe']);
    await page.waitForTimeout(2500);
    await context.close();
    await video.saveAs(join(folder,'capture.webm'));
    await video.delete();
    await writeFile(join(folder,'capture.json'), JSON.stringify({
      started, browser:browser.version(), viewport:size, offset, speed:1, samples, errors
    },null,2)+'\n');
  }
  assert.deepEqual(errors,[]);
} finally {
  await browser.close();
}
