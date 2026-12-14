import type { Camera, Observation } from '../dashboard/CameraSources';

export type Entry = Camera & {
  clip_sha256?: string | null;
  public?: { lat: number | null; lon: number | null; page: string | null } | null;
  registered_edge?: string | null; registered_direction?: string | null;
};
export type Frame = Observation & { sample_after_ms?: number; retry_after_s?: number; http_status?: number;
  traffic_observation?: { media_time_s?: number | null } };
export type Sample = { stamp: string; count: number | null; occupancy: number | null; model: string; version: number; replayFrame?: number | null };
export type Tile = {
  status: string; deadline?: number; frame?: Frame; history: Sample[]; coverage?: string;
};
export const allowed = (c: Entry) => c.allow_preview && (
  (c.source_type === 'REPLAY' && c.rights_status === 'PROJECT_FIXTURE') ||
  (['SNAPSHOT','VIDEO'].includes(c.source_type) && c.rights_status === 'AUTHORIZED')
);
export function freshness(c: Entry, tile?: Tile) {
  if (tile?.status === 'STALE') return 'STALE';
  if (c.source_type === 'REPLAY') return 'REPLAY';
  return tile ? tile.status === 'FRESH' ? 'FRESH' : 'UNKNOWN' : c.health.freshness;
}
export function matches(c: Entry, tile: Tile | undefined, filter: {
  direction: string; coverage: string; age: string; edges: string[]; text: string;
}) {
  return (!filter.edges.length || filter.edges.includes(c.registered_edge ?? '')) &&
    (!filter.direction || (c.registered_direction || 'UNKNOWN') === filter.direction) &&
    (!filter.coverage || (tile?.coverage ?? c.coverage_status) === filter.coverage) &&
    (!filter.age || freshness(c,tile) === filter.age) &&
    [c.id, c.name, c.registered_edge].join(' ').toLowerCase().includes(filter.text.trim().toLowerCase());
}

export function fail(status: string, previous?: Tile): Tile {
  return {status, history:previous?.history ?? [], coverage:'UNKNOWN'};
}
export function accept(c: Entry, frame: Frame, start: number, now: number, previous?: Tile): Tile {
  const replay = c.source_type === 'REPLAY';
  if (!allowed(c) || frame.source_id !== c.id || frame.source_type !== c.source_type ||
      frame.mode !== (replay ? 'DEMO_FIXTURE' : 'AUTHORIZED_READ_ONLY')) return fail('UNAVAILABLE',previous);
  if (frame.status === 'FORBIDDEN' || frame.http_status === 403) return fail('403', previous);
  if (frame.status === 'RATE_LIMITED' || frame.http_status === 429) return fail('429', previous);
  const deadline = replay ? now + 10000 : start + (frame.fresh_for_s ?? 0) * 1000;
  if (frame.freshness === 'STALE' || frame.status === 'STALE') return fail('STALE',previous);
  if (!['OK','DUPLICATE'].includes(frame.status)) return fail('OFFLINE',previous);
  if (!replay && (frame.freshness !== 'FRESH' || !Number.isFinite(Date.parse(frame.captured_at ?? '')) ||
      !Number.isFinite(deadline))) return fail('UNKNOWN',previous);
  if (now >= deadline) return fail('STALE',previous);
  const t = frame.traffic_observation;
  if (t?.quality_flags.includes('OCCLUDED')) return fail('OCCLUDED',previous);
  const stamp = replay ? t?.media_time_s == null ? '' : t.media_time_s.toFixed(3) + ' s' : frame.captured_at!;
  const valid = t?.quality === 'USABLE' && !t.quality_flags.length && !!frame.coverage?.geometry &&
    frame.coverage.status !== 'UNKNOWN';
  const counts = valid && t.counts ? Object.values(t.counts) : [];
  const row = {
    stamp, count: counts.length ? counts.reduce((a,b)=>a+b,0) : null,
    occupancy: valid ? t.occupancy_proxy : null, model:t?.model_id ?? '—',
    version:frame.coverage?.roi_version ?? 0, replayFrame:frame.replay_frame,
  };
  const history = previous?.history ?? [];
  const last = history[history.length-1];
  const series = last && (last.model !== row.model || last.version !== row.version) ? [] : history;
  return {
    status: replay ? 'REPLAY' : 'FRESH', frame, deadline, coverage:frame.coverage?.status,
    history: !stamp ? series : series[series.length-1]?.stamp === stamp ?
      [...series.slice(0,-1), row] : [...series.slice(-29), row],
  };
}

// Pull only the visible sources. No pending timer can enqueue a second read for
// a busy source. Oldest request wins the next slot, including after a resize.
export class WallQueue {
  private active = new Map<string, AbortController>();
  private due = new Map<string, number>();
  private order = new Map<string, number>();
  private serial = 0;
  poll(ids: string[], low: boolean, now: number, read: (id: string, signal: AbortSignal) => Promise<number>) {
    for (const [id, request] of this.active) {
      if (!ids.includes(id)) request.abort();
    }
    const limit = low ? 1 : 2;
    const ready = ids.filter(id => !this.active.has(id) && now >= (this.due.get(id) ?? 0));
    ready.sort((a,b) => (this.order.get(a) ?? 0) - (this.order.get(b) ?? 0));
    for (const id of ready) {
      if (this.active.size >= limit) break;
      const request = new AbortController();
      this.active.set(id, request);
      this.order.set(id, ++this.serial);
      void read(id, request.signal).then(delay => {
        if (!request.signal.aborted) this.due.set(id, performance.now() + Math.max(low ? 5000 : 500, delay));
      }).finally(() => this.active.delete(id));
    }
  }
  retry(id: string) {
    if (this.due.get(id) === Infinity) this.due.delete(id);
  }
  close() { this.active.forEach(req => req.abort()); }
}
