export const zones = ['node_a', 'node_b', 'node_c', 'node_d'] as const;
export type Zone = typeof zones[number];

type Link = { edge_id: string; edge_ids?: string[]; name: string; expires_at: number };
type FeederReview = {
  feeder: string; parallel: string[]; reason: string; risk: string; expires_at: number;
  queue_upper: number | null; receiving: number | null; parallel_receiving: number | null;
  wait_upper_s: number | null;
};
type Turn = { from_sumo_edge: string; to_sumo_edge: string; expires_at: number };
export type Advisory = {
  feeder_review?: FeederReview | null;
  mission_id: string; route_version: number; zone: Zone; sequence: number;
  from_edge: string; to_edge: string; severity: 'NOTICE' | 'WARNING'; message: string;
  valid_from: number; expires_at: number; alternative_link: Link | null; gated_turn: Turn | null;
};
export type Snapshot = {
  mode: 'SIMULATOR_MOCK'; source: 'DISPATCH_VMS' | 'CITIZEN_DEMO'; instance: string; revision: number;
  as_of: number; events: Advisory[];
};

// One receiver per subscription. A complete snapshot replaces the previous area's messages.
export class AdvisoryReceiver {
  private packet: Snapshot | null = null;
  private retired = new Set<string>();
  private started = 0;
  private connected = false;

  private readonly area: readonly string[];
  private readonly source: Snapshot['source'];
  constructor(area: readonly string[], source: Snapshot['source'] = 'DISPATCH_VMS') {
    this.area = area;
    this.source = source;
  }

  validate(packet: Snapshot) {
    if (packet.mode !== 'SIMULATOR_MOCK' || packet.source !== this.source ||
        !packet.instance || !Number.isFinite(packet.as_of) || !Number.isSafeInteger(packet.revision) ||
        !Array.isArray(packet.events)) throw new Error('Invalid advisory feed');
  }

  accept(packet: Snapshot, requestStarted: number) {
    this.validate(packet);
    if (this.retired.has(packet.instance) || requestStarted < this.started) return false;
    const old = this.packet;
    if (old?.instance === packet.instance &&
        (packet.revision < old.revision || packet.as_of < old.as_of ||
         (packet.revision === old.revision && packet.as_of === old.as_of))) return false;
    if (old && old.instance !== packet.instance) this.retired.add(old.instance);
    this.packet = packet;
    this.started = requestStarted;
    this.connected = true;
    return true;
  }

  offline() { this.connected = false; }

  read(clock: number) {
    const packet = this.packet;
    // Anchor server time at request start so network delay can only shorten the local TTL.
    const now = (packet?.as_of ?? 0) + (clock - this.started) / 1000;
    const events = this.connected && packet ? packet.events
      .filter(e => this.area.includes(e.zone) && e.valid_from <= now && now < e.expires_at)
      .map(e => ({ ...e, alternative_link: e.alternative_link && now < e.alternative_link.expires_at ? e.alternative_link : null,
        ...(e.feeder_review && now >= e.feeder_review.expires_at ? { feeder_review: null } : {}),
        gated_turn: e.gated_turn && now < e.gated_turn.expires_at ? e.gated_turn : null })) : [];
    const next = Math.min(...events.flatMap(e => [e.expires_at, e.alternative_link?.expires_at ?? Infinity,
      e.gated_turn?.expires_at ?? Infinity, e.feeder_review?.expires_at ?? Infinity]));
    return { events, connected: this.connected, nextMs: (next - now) * 1000,
      now, asOf: packet?.as_of, revision: packet?.revision };
  }
}

export function boardEvent(events: Advisory[], zone: string) {
  const local = events.filter(e => e.zone === zone);
  return local.find(e => e.severity === 'WARNING') ?? local[0];
}

export function advisoryVersion(event: Advisory) {
  return 'v' + event.route_version + ' · #' + event.sequence;
}
