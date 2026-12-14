import assert from 'node:assert/strict';
import test from 'node:test';
import { AdvisoryReceiver, boardEvent } from '../src/features/corridor/networkFeed.ts';

const event = { zone: 'node_a', mission_id: 'disp-a', route_version: 1, sequence: 1,
  severity: 'NOTICE', valid_from: 100, expires_at: 108,
  alternative_link: { edge_id: 'alt', expires_at: 104 }, gated_turn: null };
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
