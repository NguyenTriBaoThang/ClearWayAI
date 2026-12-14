import type { AdvisoryReceiver, Snapshot } from '../corridor/networkFeed';

export const profiles = {
  normal: 'Normal',
  latency: 'Delay · 1.5 s',
  loss: 'Drop every second packet',
  reorder: 'Out of order',
  offline: 'Disconnect',
} as const;
export type Profile = keyof typeof profiles;

type Frame = { packet: Snapshot; started: number; delivery: number };

// A mock RSU transmits complete snapshots. The OBU keeps the original TTL even
// when the frame spends time in this queue. All times here are monotonic ms.
export class V2XBridge {
  private queue: Frame[] = [];
  private sent = 0;
  private dropped = 0;
  private ignored = 0;
  private delay: number | null = null;
  private readonly receiver: AdvisoryReceiver;
  private readonly profile: Profile;

  constructor(receiver: AdvisoryReceiver, profile: Profile) {
    this.receiver = receiver;
    this.profile = profile;
  }

  send(packet: Snapshot, started: number, received: number) {
    if (this.profile === 'offline') return;
    this.receiver.validate(packet);
    if (packet.events.some(item =>
      !Number.isSafeInteger(item.sequence) || !Number.isSafeInteger(item.route_version) ||
      !Number.isFinite(item.valid_from) || !Number.isFinite(item.expires_at) ||
      item.valid_from >= item.expires_at || typeof item.from_edge !== 'string' ||
      typeof item.to_edge !== 'string' || typeof item.message !== 'string' ||
      (item.alternative_link && (
        !Number.isFinite(item.alternative_link.expires_at) ||
        typeof item.alternative_link.edge_id !== 'string' ||
        typeof item.alternative_link.name !== 'string' ||
        (item.alternative_link.edge_ids && (!Array.isArray(item.alternative_link.edge_ids) ||
          !item.alternative_link.edge_ids.every(id => typeof id === 'string')))
      ))
    )) throw Error('Invalid advisory frame');
    this.sent++;
    if (this.profile === 'loss' && this.sent % 2 === 0) {
      this.dropped++;
      return;
    }
    const lag = this.profile === 'latency' ? 1500
      : this.profile === 'reorder' && this.sent % 2 === 1 ? 2200 : 0;
    this.queue.push({ packet, started, delivery: received + lag });
  }

  disconnect() {
    this.queue = [];
    this.delay = null;
    this.receiver.offline();
  }

  read(clock: number) {
    const ready = this.queue.filter(frame => frame.delivery <= clock);
    this.queue = this.queue.filter(frame => frame.delivery > clock);
    for (const frame of ready.sort((a, b) => a.delivery - b.delivery)) {
      if (this.receiver.accept(frame.packet, frame.started)) {
        this.delay = Math.round(clock - frame.started);
      } else this.ignored++;
    }
    const view = this.receiver.read(clock);
    return {
      ...view, delay: this.delay, dropped: this.dropped, ignored: this.ignored,
      sent: this.sent, pending: this.queue.length,
      degraded: this.profile !== 'normal' && this.profile !== 'offline',
    };
  }
}

// A tab owns this example. Updating or cancelling never writes to Dispatch.
export function demoPacket(seed: Snapshot, revision: number, elapsedMs: number): Snapshot {
  if (seed.source !== 'CITIZEN_DEMO' || seed.events.length !== 1) throw Error('Invalid example');
  const as_of = seed.as_of + elapsedMs / 1000;
  const event = seed.events[0];
  return {
    ...seed, revision, as_of,
    events: revision >= 3 || as_of >= event.expires_at ? [] : [{
      ...event, sequence: revision, route_version: revision,
      severity: revision === 1 ? 'NOTICE' : 'WARNING',
      alternative_link: revision === 1 ? event.alternative_link : null,
    }],
  };
}
