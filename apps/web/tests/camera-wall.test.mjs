import test from 'node:test';
import assert from 'node:assert/strict';
import {allowed,accept,matches,WallQueue} from '../src/features/cameras/wall.ts';

const camera = { id:'unit', source_type:'VIDEO', rights_status:'AUTHORIZED', allow_preview:true,
  health:{freshness:'UNKNOWN'},registered_edge:'E2',registered_direction:'EB',coverage_status:'UNKNOWN'};
function frame(i) {
  return {source_id:'unit',source_type:'VIDEO',mode:'AUTHORIZED_READ_ONLY',status:'OK',
    captured_at:new Date(i*1000).toISOString(),freshness:'FRESH',fresh_for_s:1,preview_png:'test',
    coverage:{status:'METRIC',geometry:{},roi_version:2},
    traffic_observation:{model_id:'test',quality:'USABLE',quality_flags:[],counts:{car:i,bus:0},occupancy_proxy:0}};
}
test('filter by directed route, coverage and current freshness, never infer a direction from a name',()=>{
  const query={direction:'EB',coverage:'METRIC',age:'FRESH',edges:['E1','E2'],text:'Unit'};
  const tile=accept(camera,frame(0),100,150);
  assert.ok(matches(camera,tile,query));
  assert.ok(!matches({...camera,registered_direction:null},tile,query));
  assert.ok(!matches(camera,tile,{...query,edges:['E1']}));
  assert.ok(!matches(camera,tile,{...query,age:'STALE'}));
  assert.ok(!allowed({...camera,allow_preview:false}));
  assert.ok(!allowed({...camera,rights_status:'BLOCKED_EXTERNAL'}));
});
test('protect source identity, reject expired readings and preserve unknown vs zero',()=>{
  const f=frame(0);
  const tile=accept(camera,f,100,1099);
  assert.equal(tile.history[0].count,0);
  assert.equal(tile.history[0].occupancy,0);
  assert.equal(accept(camera,f,100,1100).status,'STALE');
  for(const patch of [{source_id:'other'}, {mode:'DEMO_FIXTURE'}, {status:'FORBIDDEN'}, {http_status:429},
    {freshness:'UNKNOWN'}, {traffic_observation:{quality_flags:['OCCLUDED']}}]) {
    assert.equal(accept(camera,{...f,...patch},100,150).frame,undefined);
  }
  f.traffic_observation.quality='UNKNOWN';
  assert.equal(accept(camera,f,100,150).history[0].count,null);
});
test('deduplicate bounded history and split it at detector or ROI changes',()=>{
  let tile;
  for(let i=0;i<50;i++) tile=accept(camera,frame(i),100,150,tile);
  assert.equal(tile.history.length,30);
  assert.equal(tile.history[0].count,20);
  assert.equal(accept(camera,frame(49),100,150,tile).history[0].count,20);
  const next=frame(50);
  next.coverage.roi_version++;
  assert.equal(accept(camera,next,100,150,tile).history.length,1);
  next.coverage.roi_version--;
  next.traffic_observation.model_id='updated';
  assert.equal(accept(camera,next,100,150,tile).history.length,1);
});
test('no duplicate or unbounded reads, abort invisible tiles, enforce retry and fairness',async()=>{
  const queue=new WallQueue(), reads=[];
  const read=(id,signal)=>new Promise(resolve=>reads.push({id,signal,resolve}));
  const ids=['a','b','c'];
  for(let i=0;i<30;i++)queue.poll(ids,false,performance.now(),read);
  assert.deepEqual(reads.map(r=>r.id),['a','b']);
  queue.poll(['a','c'],true,performance.now(),read);
  assert.ok(reads[1].signal.aborted);
  reads[0].resolve(60000);
  reads[1].resolve(0);
  await new Promise(resolve=>setImmediate(resolve));
  queue.poll(ids,true,performance.now()+1000,read);
  assert.equal(reads[2].id,'c');
  queue.close();
  assert.ok(reads[2].signal.aborted);
});
