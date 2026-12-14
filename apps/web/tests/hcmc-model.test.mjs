import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { local, yaw, sampleFrame, colors, statusColor, registration, signalAt, lodFor } from '../src/features/digital-twin/hcmcModel.ts';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { createHash } from 'node:crypto';
import { decode } from '../src/features/digital-twin/observation/model.ts';

const twin = JSON.parse(readFileSync(new URL('../public/twin/hcmc.json', import.meta.url), 'utf8'));

test('camera data must be fresh and scoped to its capture clock, ROI, type and source', () => {
  const camera = { id:'a', source_type:'VIDEO', allow_preview:true };
  const packet = {
    source_id:'a', mode:'AUTHORIZED_READ_ONLY', source_type:'VIDEO', status:'OK', freshness:'FRESH',
    captured_at:new Date(1000).toISOString(), fresh_for_s:0.25,
    coverage:{status:'METRIC',roi_version:1,calibration_version:1,geometry:twin.camera.roi},
    traffic_observation:{source_id:'a',roi_version:1,quality:'USABLE',quality_flags:[],counts:{car:0}},
    ground_layer:{status:'TRACKING',plane:'CAMERA_LOCAL_M',clock_s:1,boundary:twin.camera.roi.road_surface,
      tracks:[{id:'a/session/1',points:[[0,0],[1,1]],times_s:[0.9,1],radius_m:0.2}]},
  };
  assert.equal(decode(camera,packet,249).ground.tracks.length,1);
  assert.equal(decode(camera,packet,250).status,'STALE');
  assert.equal(decode(camera,packet,250).count,undefined);
  for (const patch of [{source_id:'b'},{source_type:'SNAPSHOT'},{captured_at:null},
    {captured_at:new Date(2000).toISOString()},{mode:'DEMO_FIXTURE'},
    {coverage:{...packet.coverage,roi_version:2}}]) {
    assert.equal(decode(camera,{...packet,...patch},0).ground,undefined);
  }
  assert.equal(decode({...camera,allow_preview:false},packet,0).ground,undefined);
  packet.coverage.status = 'PROXY_ONLY';
  const aggregate = decode(camera,packet,100);
  assert.equal(aggregate.status,'BLOCKED_DATA');
  assert.equal(aggregate.count,0);
  assert.equal(aggregate.ground,undefined);
  packet.traffic_observation.counts = null;
  assert.equal(decode(camera,packet,100).count,null);
});

test('UTM 48N ↔ SUMO ↔ Three.js ↔ WGS84 agrees with independent OSM node coordinates', () => {
  const crs = registration(twin.graph);
  const osm = {
    411917834: [106.6860858, 10.7789718], 411926607: [106.6872153, 10.7800648],
    411926415: [106.6884593, 10.7812471], 411926403: [106.6896689, 10.7823954],
  };
  const distance = ([x, y], [a, b]) => Math.hypot(x-a, y-b);
  for (const node of twin.graph.nodes) {
    assert.ok(distance(crs.fromWgs84(osm[node.id]), node.center) < 0.01);
    assert.ok(distance(crs.toWgs84(node.center), osm[node.id]) < 1e-7);
  }
  for (const lane of twin.graph.lanes) for (const point of lane.shape) {
    const world = local(point, crs.origin);
    const geo = crs.toWgs84(crs.worldToSumo(world));
    assert.ok(distance(crs.fromWgs84(geo), point) < 1e-5);
  }
});

test('signal heads follow their own inbound lanes and fixed-time cycle even after seeking', () => {
  const seen = new Set();
  for (const node of twin.graph.nodes) {
    assert.ok(node.approaches.some(a => a.edge === node.feeder));
    for (const a of node.approaches) {
      const cycle = a.phases.reduce((n, [seconds]) => n + seconds, 0);
      let elapsed = 0;
      for (const [duration, state] of a.phases) {
        assert.equal(signalAt(a, elapsed), state);
        assert.equal(signalAt(a, elapsed + duration - 0.01 + cycle), state);
        elapsed += duration;
      }
      for (const id of a.lanes) {
        assert.ok(!seen.has(id));
        seen.add(id);
        const lane = twin.graph.lanes.find(l => l.id === id);
        assert.equal(lane.kind, 'road');
        const [x, y] = lane.shape.at(-1);
        assert.ok(Math.hypot(x-node.center[0], y-node.center[1]) < 25);
      }
    }
  }
  assert.equal(seen.size, 21);
});

test('pinned GLB is licensed, front-aligned and sized to the SUMO demand at both levels of detail', async () => {
  const asset = name => readFileSync(new URL('../public/twin/' + name, import.meta.url));
  const manifest = JSON.parse(asset('manifest.json'));
  for (const [name, item] of Object.entries(manifest.assets)) {
    assert.equal(createHash('sha256').update(asset(name)).digest('hex'), item.sha256);
  }
  const bytes = asset('fleet.glb');
  const { scene } = await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length), '');
  assert.match(scene.userData.license, /MIT License/);
  assert.equal(scene.userData.forward, '+Z');
  for (const [kind, w, l] of [['car',1.9,4.6],['motorcycle',0.7,1.9],['bus',2.5,11],['ambulance',2.2,6.5]]) {
    const { geometry } = scene.getObjectByName(kind);
    geometry.computeBoundingBox();
    const { min, max } = geometry.boundingBox;
    assert.ok(Math.abs(max.z) < 1e-5 && Math.abs(min.y) < 1e-5);
    assert.ok(Math.abs(min.z + l) < 1e-5 && Math.abs(max.x-min.x-w) < 1e-5);
  }
  assert.equal(lodFor(160**2), 'detail');
  assert.equal(lodFor(161**2), 'simple');
});

test('SUMO metres and clockwise bearings map to Three.js +Z vehicle noses', () => {
  assert.deepEqual(local([203, 104], [200, 100]), [3, -4]);
  for (const [angle, x, z] of [
    [0, 0, -1],
    [90, 1, 0],
    [180, 0, 1],
    [270, -1, 0],
  ]) {
    assert.ok(Math.abs(Math.sin(yaw(angle)) - x) < 1e-10);
    assert.ok(Math.abs(Math.cos(yaw(angle)) - z) < 1e-10);
  }
  const { trace } = twin;
  const ev = (t) => sampleFrame(trace, t).find((row) => row[0] === trace.ev);
  const a = ev(61),
    b = ev(61.5);
  const [dx, dz] = local([b[1], b[2]], [a[1], a[2]]);
  const dot = dx * Math.sin(yaw(a[3])) + dz * Math.cos(yaw(a[3]));
  assert.ok(dx > 0 && dz < 0 && dot / Math.hypot(dx, dz) > 0.999);
  assert.equal(ev(60.5), undefined);
  assert.deepEqual(ev(134.25), ev(134));
  assert.notDeepEqual(ev(134.5), ev(134));
  assert.equal(ev(twin.run.arrival_s), undefined);
});

test('interpolation uses vehicle identity and shortest heading without extrapolation', () => {
  const trace = {
    frames: [
      [[3, 0, 4, 359, 2]],
      [
        [2, 5, 6, 120, 9],
        [3, 2, 6, 1, 4],
      ],
    ],
    step: 0.5,
  };
  assert.deepEqual(sampleFrame(trace, 0.25), [[3, 1, 5, 360, 3]]);
  assert.deepEqual(sampleFrame(trace, 1), []);
});

test('readiness expires and requires a SUMO observation', () => {
  const ready = { source: 'SUMO', observed: 20, until: 25, state: 'READY' };
  assert.equal(statusColor(ready, 20), colors['Verified ready (simulation)']);
  for (const t of [19, 25, 26]) assert.equal(statusColor(ready, t), colors.Unknown);
  assert.equal(statusColor({ ...ready, source: 'REPLAY' }, 21), colors.Unknown);
  assert.equal(statusColor(undefined, 21), colors.Unknown);
  assert.equal(statusColor({ ...ready, state: 'GATING' }, 21), colors['Preparing / gating']);
  assert.equal(statusColor({ ...ready, state: 'BLOCKED' }, 21), colors.Blocked);
});
