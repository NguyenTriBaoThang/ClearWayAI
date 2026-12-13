import test from 'node:test';
import assert from 'node:assert/strict';
import { demoTrip } from '../src/features/dashboard/demoTrip.ts';

test('dashboard and corridor share the same simulation clock and reset point', () => {
  const trip = (time) => demoTrip(time, 'amb_emergency', true, false);
  assert.equal(trip(0).progress, 0);
  assert.ok(Math.abs(trip(30).progress - 0.5) < 1e-10);
  assert.ok(Math.abs(trip(30).eta - 30) < 1e-10);
  assert.equal(trip(61).speed, 0);
  assert.equal(trip(61).progress, 1);
  assert.deepEqual(trip(70), trip(0));
});

test('traffic, weather, priority and obstacle controls change the preview', () => {
  const trip = (scenario, enabled = true, blocked = false) => demoTrip(12, scenario, enabled, blocked);
  const peak = trip('peak_congestion');
  assert.ok(peak.x < trip('adverse_weather').x);
  assert.ok(trip('adverse_weather').x < trip('amb_emergency').x);
  const blocked = trip('peak_congestion', true, true);
  assert.equal(blocked.x, peak.x);
  assert.equal(blocked.speed, 0);
  assert.equal(blocked.eta, null);
  assert.equal(trip('normal_mixed', false).progress, 0);
});
