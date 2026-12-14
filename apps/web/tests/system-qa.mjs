// Local fixture QA. The parent blocks all external HTTP and disables camera ingestion.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { cpus, totalmem, platform, arch } from 'node:os';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const root = fileURLToPath(new URL('../../../',import.meta.url));
const api = 'http://127.0.0.1:8000';
const percentile = (values,p) => [...values].sort((a,b)=>a-b)[Math.ceil(values.length*p)-1];

async function measureApi() {
  const result = {};
  for (const path of ['/health','/api/v2/dispatch/console?mode=OBSERVE','/api/v2/cameras','/api/v2/shadow/status']) {
    const samples = [];
    for (let i = 0; i < 33; i++) {
      const start = performance.now();
      const response = await fetch(api+path);
      assert.equal(response.status,200);
      const data = await response.json();
      if (path.endsWith('shadow/status')) assert.equal(data.pilot,'BLOCKED_EXTERNAL');
      if (i >= 3) samples.push(+(performance.now()-start).toFixed(2));
    }
    result[path] = {samples_ms:samples, p95_ms:percentile(samples,.95)};
  }
  return result;
}

async function capture(page, output, width, height) {
  await page.setViewportSize({width,height});
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
  const size = await page.evaluate(() => {
    const canvas = document.querySelector('.legacy-twin canvas');
    const rect = canvas.getBoundingClientRect();
    return {width:innerWidth, height:innerHeight, overflow:document.documentElement.scrollWidth-innerWidth,
      canvasWidth:rect.width,canvasHeight:rect.height,lang:document.documentElement.lang};
  });
  await page.screenshot({path:join(output,'dashboard-'+width+'.png'),timeout:45000});
  return size;
}

async function measureFrames(page) {
  return page.evaluate(async () => {
    const canvas = document.querySelector('.legacy-twin canvas');
    const gl = canvas.getContext('webgl2');
    const ext = gl?.getExtension('WEBGL_debug_renderer_info');
    const start = performance.now();
    const samples = [];
    let frames = 0;
    await new Promise(resolve => {
      function sample() {
        frames++;
        if (frames%10===0) samples.push({
          cpuRenderMs:Number(canvas.dataset.frameMs), calls:Number(canvas.dataset.calls),
          triangles:Number(canvas.dataset.triangles)
        });
        if (performance.now()-start<10000) requestAnimationFrame(sample);
        else resolve();
      }
      requestAnimationFrame(sample);
    });
    const seconds = (performance.now()-start)/1000;
    return {renderer:ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : null,
      seconds,frames,fps:+(frames/seconds).toFixed(2),samples};
  });
}

export async function dashboard(page,output,pid) {
  const runner = spawn(process.env.QA_PYTHON || 'python',['scripts/system_qa.py','--sample',String(pid),'--output',output],{
    cwd:root, windowsHide:true,stdio:['pipe','inherit','inherit']
  });
  const closed = once(runner,'exit');
  const audit = {platform:platform(),arch:arch(),cpu:cpus()[0].model,logicalCpus:cpus().length,
    ramGiB:+(totalmem()/2**30).toFixed(2),browser:page.context().browser().version(),
    playwright:require('playwright/package.json').version,viewports:[]};
  try {
    audit.api = await measureApi();
    console.log('Local API measured.');
    await page.goto('http://127.0.0.1:3000/dashboard',{waitUntil:'domcontentloaded'});
    await page.locator('.legacy-twin canvas[data-calls]').waitFor();
    assert.equal(await page.locator('.ops-avatar').innerText(), 'ĐP');
    await page.evaluate(()=>document.fonts.ready);
    audit.viewports.push(await capture(page,output,1440,900));
    audit.render=await measureFrames(page);
    for (const [w,h] of [[1920,1080],[390,844],[1254,1254]]) {
      audit.viewports.push(await capture(page,output,w,h));
    }
    await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
    audit.accessibility=await page.evaluate(async()=>{
      const result=await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});
      return {version:window.axe.version,passes:result.passes.length,manual:result.incomplete.length,
        violations:result.violations.map(({id,impact,nodes})=>({id,impact,count:nodes.length,
          examples:nodes.slice(0,4).map(n=>n.target),
          colors:[...new Set(nodes.map(n=>n.any[0]?.data).filter(d=>d?.fgColor)
            .map(d=>[d.fgColor,d.bgColor,d.contrastRatio].join(' ')))]}))};
    });
    console.log('Measured dashboard',audit.viewports,audit.render.fps,audit.accessibility.violations.map(v=>v.id));
    for (const view of audit.viewports) {
      assert.equal(view.lang, 'vi');
      assert.equal(view.overflow, 0);
      if (view.width === 1440) assert.ok(view.canvasHeight >= 380);
      if (view.width === 1920) assert.ok(view.canvasHeight >= 520);
    }
    assert.deepEqual(audit.accessibility.violations, []);
    await page.evaluate(()=>localStorage.setItem('clearway.language','en'));
    await page.reload({waitUntil:'domcontentloaded'});
    await page.locator('.camera-sources-panel summary').click();
    assert.equal(await page.locator('.ops-avatar').innerText(), 'OP');
    await page.getByAltText('Synthetic road replay frame').waitFor();
    await page.route('**/clearway-road-replay/observation?*',async route=>{
      const response = await route.fetch();
      const data = await response.json();
      await route.fulfill({response,json:{...data,freshness:'STALE'}});
    });
    await page.getByRole('button',{name:'Refresh observation'}).click();
    const sample = page.getByRole('region',{name:'Camera congestion'});
    await sample.getByText(/frame has expired/).waitFor();
    assert.match(await sample.innerText(),/Congestion UNKNOWN/);
    assert.equal(await sample.locator('dl,img').count(),0);
    await page.unroute('**/clearway-road-replay/observation?*');
    audit.staleCamera='UNKNOWN_WITHOUT_PREVIEW';
    console.log('Stale fixture hidden.');
    return audit;
  } finally {
    runner.stdin.end();
    const [code]=await closed;
    assert.equal(code,0,'Process sampler exited without measurements');
  }
}
