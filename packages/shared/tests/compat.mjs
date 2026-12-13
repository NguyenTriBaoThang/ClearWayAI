import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { readReviewRecord } from '../src/compat.ts';

const records = JSON.parse(readFileSync(0, 'utf8'));
const kinds = ['Mission', 'Route', 'Observation', 'SignalPlan', 'Readiness', 'Advisory', 'Snapshot'];
assert.deepEqual(records.map(row => row.kind), [...kinds, ...kinds]);
for (const row of records) {
  assert.deepEqual(readReviewRecord(row), row);
  for (const key of Object.keys(row)) {
    const missing = { ...row };
    delete missing[key];
    assert.throws(() => readReviewRecord(missing));
  }
  assert.throws(() => readReviewRecord({ ...row, source_mode: 'LIVE_CONNECTED' }));
  assert.throws(() => readReviewRecord({ ...row, real_actuator_permitted: true }));
}
const [mission, route, obs, , state, advisory, snapshot] = records.slice(7);
assert.throws(() => readReviewRecord({ ...mission, scene: { lat: 106, lon: 10 } }));
assert.throws(() => readReviewRecord({ ...route, distance_m: -1 }));
assert.throws(() => readReviewRecord({ ...obs, speed_mps: Infinity }));
assert.throws(() => readReviewRecord({ ...state, state: 'READY', valid_until_s: null }));
assert.throws(() => readReviewRecord({ ...advisory, expires_at_s: advisory.timestamp_s }));
assert.throws(() => readReviewRecord({ ...snapshot, event: 'mission', sequence: 3 }, 1));
assert.equal(readReviewRecord({ ...snapshot, event: 'plan', sequence: 2 }, 1).sequence, 2);
