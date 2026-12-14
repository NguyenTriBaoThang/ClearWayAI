import assert from 'node:assert/strict';
import test from 'node:test';
import { AdvisoryReceiver, boardEvent } from '../src/features/corridor/networkFeed.ts';
import { demoPacket, V2XBridge } from '../src/features/citizen/bridge.ts';

const event = { zone: 'node_a', mission_id: 'disp-a', route_version: 1, sequence: 1,
  from_edge: 'a', to_edge: 'b', message: 'test',
  severity: 'NOTICE', valid_from: 100, expires_at: 108,
  alternative_link: { edge_id: 'alt', name: 'Bypass', expires_at: 104 }, gated_turn: null };
const packet = { mode: 'SIMULATOR_MOCK', source: 'DISPATCH_VMS', instance: 'one',
  as_of: 100, revision: 1, events: [event] };

test('branch observations expire independently of the main notice', () => {
  const receiver = new AdvisoryReceiver(['node_a']);
  receiver.accept({ ...packet, events: [{ ...event, feeder_review: {
    feeder: 'in', risk: 'FULL', expires_at: 102,
  }, alternative_link: null }] }, 0);
  assert.equal(receiver.read(0).nextMs, 2000);
  assert.equal(receiver.read(1999).events[0].feeder_review.risk, 'FULL');
  assert.equal(receiver.read(2000).events[0].feeder_review, null);
});

test('local clock expires a link and board even with no next packet', () => {
  const receiver = new AdvisoryReceiver(['node_a']);
  receiver.accept(packet, 2000);
  assert.equal(receiver.read(5999).events[0].alternative_link.edge_id, 'alt');
  assert.equal(receiver.read(6000).events[0].alternative_link, null);
  receiver.accept(packet, 8000);
  assert.deepEqual(receiver.read(10000).events, []);
});

test('reordered packets cannot resurrect withdrawn or superseded messages', () => {
  const receiver = new AdvisoryReceiver(['node_a']);
  receiver.accept(packet, 1000);
  receiver.accept({ ...packet, revision: 2, as_of: 101, events: [] }, 2000);
  receiver.accept(packet, 2001);
  assert.deepEqual(receiver.read(2002).events, []);
  receiver.accept({ ...packet, instance: 'restart', revision: 0, events: [] }, 3000);
  receiver.accept({ ...packet, revision: 3 }, 3010);
  assert.deepEqual(receiver.read(3020).events, []);
});

test('offline clears immediately and reconnect uses a fresh zone snapshot', () => {
  const receiver = new AdvisoryReceiver(['node_b']);
  const local = { ...event, zone: 'node_b' };
  receiver.accept({ ...packet, events: [event, local] }, 0);
  assert.deepEqual(receiver.read(0).events, [local]);
  receiver.offline();
  assert.deepEqual(receiver.read(1).events, []);
  receiver.accept({ ...packet, revision: 4, as_of: 103, events: [event, local] }, 3000);
  assert.equal(receiver.read(3000).connected, true);
  assert.equal(boardEvent(receiver.read(3000).events, 'node_b').mission_id, 'disp-a');
  assert.equal(boardEvent(receiver.read(3000).events, 'node_a'), undefined);
});

test('RSU latency counts against the original notice and alternative deadlines', () => {
  const bridge = new V2XBridge(new AdvisoryReceiver(['node_a']), 'latency');
  bridge.send(packet, 0, 250);
  assert.equal(bridge.read(1749).connected, false);
  assert.equal(bridge.read(1750).delay, 1750);
  assert.equal(bridge.read(4000).events[0].alternative_link, null);
  assert.equal(bridge.read(8000).events.length, 0);
});

test('delayed publish cannot undo a newer cancellation, even across restarts', () => {
  for (const instance of ['one', 'restart']) {
    const bridge = new V2XBridge(new AdvisoryReceiver(['node_a']), 'reorder');
    bridge.send(packet, 0, 0);
    bridge.send({ ...packet, instance, as_of: 101, revision: 2, events: [] }, 1000, 1000);
    assert.equal(bridge.read(1000).connected, true);
    const later = bridge.read(2400);
    assert.equal(later.ignored, 1);
    assert.deepEqual(later.events, []);
  }
});

test('loss is visible and the next complete snapshot clears the old area', () => {
  const bridge = new V2XBridge(new AdvisoryReceiver(['node_a']), 'loss');
  bridge.send(packet, 0, 0);
  const clear = { ...packet, revision: 2, as_of: 101, events: [] };
  bridge.send(clear, 1000, 1000);
  assert.equal(bridge.read(1000).dropped, 1);
  assert.equal(bridge.read(1000).events.length, 1);
  bridge.send({ ...clear, as_of: 102 }, 2000, 2000);
  assert.deepEqual(bridge.read(2000).events, []);
});

test('disconnect flushes delayed frames and a simulated outage never receives data', () => {
  for (const profile of ['offline', 'latency']) {
    const bridge = new V2XBridge(new AdvisoryReceiver(['node_a']), profile);
    bridge.send(packet, 0, 0);
    if (profile === 'latency') bridge.disconnect();
    assert.equal(bridge.read(2500).connected, false);
    assert.equal(bridge.read(2500).pending, 0);
  }
});

test('example is isolated, versioned and cannot be extended by retries', () => {
  const seed = { ...packet, source: 'CITIZEN_DEMO' };
  assert.throws(() => new AdvisoryReceiver(['node_a']).accept(seed, 0));
  assert.throws(() => demoPacket(packet, 1, 0));
  const update = demoPacket(seed, 2, 5000);
  assert.equal(update.events[0].route_version, 2);
  assert.equal(update.events[0].alternative_link, null);
  assert.equal(update.events[0].expires_at, event.expires_at);
  assert.deepEqual(demoPacket(seed, 3, 6000).events, []);
  assert.deepEqual(demoPacket(seed, 1, 8000).events, []);
  assert.equal(seed.events[0].route_version, 1);
});

test('reject invalid or wrong-source messages before the mock delay queue', () => {
  const bridge = new V2XBridge(new AdvisoryReceiver(['node_a']), 'latency');
  assert.throws(() => bridge.send({ ...packet, source: 'CITIZEN_DEMO' }, 0, 0));
  assert.throws(() => bridge.send({ ...packet, events: [{ ...event, expires_at: NaN }] }, 0, 0));
  assert.equal(bridge.read(2500).pending, 0);
});
