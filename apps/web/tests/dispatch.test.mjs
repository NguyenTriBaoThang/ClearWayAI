import test from 'node:test';
import assert from 'node:assert/strict';
import { validPacket, newest, coordinates, seconds, eta, phase } from '../src/features/dispatch/protocol.ts';

const state = {
  mission: { mission_id: 'demo', audit_trail: [{}] },
  mode: 'SIMULATION',
  as_of: 42,
  revision: 1,
  plan: {},
};
const first = { version: 1, sequence: 1, event: 'snapshot', data: state };

test('a fresh stream requires a full snapshot, then contiguous scoped events', () => {
  assert.ok(validPacket(first, 0, 'demo'));
  assert.ok(validPacket({ ...first, sequence: 2, event: 'mission' }, 1, 'demo'));
  for (const bad of [
    { version: 2 },
    { event: 'plan' },
    { sequence: 3 },
    { data: null },
    { data: { ...state, revision: 3 } },
  ]) {
    assert.equal(validPacket({ ...first, ...bad }, 0, 'demo'), false);
  }
  assert.equal(validPacket(first, 1, 'demo'), false);
  assert.equal(validPacket(first, 0, 'other'), false);
  assert.equal(validPacket({ ...first, event: 'plan', sequence: 3 }, 1, 'demo'), false);
});
test('delayed plan frames cannot roll back a confirmed operator action', () => {
  const next = { ...state, revision: 2 };
  assert.equal(newest(next, { ...state, as_of: 100 }), next);
  assert.equal(newest(next, { ...next, as_of: 32 }), next);
  assert.equal(newest(null, state), state);
});
test('unknown values stay distinct from observed zero and partial arrivals', () => {
  assert.equal(seconds(null), 'Unknown');
  assert.equal(seconds(0), '0.0 s');
  assert.equal(eta(undefined), 'Unknown');
  assert.equal(eta({ eta_lower_s: 5, eta_upper_s: null }), 'Unknown');
  assert.equal(phase({ status: 'RECOVERY', current_leg: 'SCENE_TO_HOSPITAL' }), 'Recovery');
  assert.equal(phase({ status: 'CANCELLED' }), 'Cancelled');
});
test('coordinate form rejects empty, malformed and reversed coordinates', () => {
  assert.deepEqual(coordinates('10.7, 106.6'), { lat: 10.7, lon: 106.6 });
  for (const text of ['', ',', '10', 'NaN,12', '106.6,10.7', 'Infinity,10'])
    assert.throws(() => coordinates(text));
});
