import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { local, yaw, sampleFrame, colors, statusColor } from '../src/features/digital-twin/hcmcModel.ts';

const twin = JSON.parse(readFileSync(new URL('../public/twin/hcmc.json', import.meta.url), 'utf8'));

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
