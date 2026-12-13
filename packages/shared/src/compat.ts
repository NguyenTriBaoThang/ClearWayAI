/** T87 read-only projection. Runtime decoders also define the exported TypeScript union. */
type Decoder<T = unknown> = (x: unknown) => T;
type Shape = Record<string, Decoder>;
type Fields<S extends Shape> = { [K in keyof S]: ReturnType<S[K]> };

function invalid(): never {
  throw new TypeError('Invalid ClearWay review contract');
}
function object(x: unknown): Record<string, unknown> {
  if (!x || typeof x !== 'object' || Array.isArray(x)) invalid();
  return x as Record<string, unknown>;
}
function fields<S extends Shape>(shape: S, value: unknown): Fields<S> {
  const input = object(value);
  if (Object.keys(input).length !== Object.keys(shape).length) invalid();
  const result: Record<string, unknown> = {};
  for (const key of Object.keys(shape)) {
    if (!Object.prototype.hasOwnProperty.call(input, key)) invalid();
    result[key] = shape[key](input[key]);
  }
  return result as Fields<S>;
}
function choice<const T extends readonly (string | number)[]>(...values: T): Decoder<T[number]> {
  return x => values.some(v => v === x) ? x as T[number] : invalid();
}
const nullable = <T>(read: Decoder<T>): Decoder<T | null> => x => x === null ? null : read(x);
const list = <T>(read: Decoder<T>): Decoder<T[]> => x => Array.isArray(x) ? x.map(read) : invalid();
const text = (x: unknown) => typeof x === 'string' && x.trim() ? x : invalid();
const range = (lo: number, hi = Infinity) => (x: unknown) =>
  typeof x === 'number' && Number.isFinite(x) && x >= lo && x <= hi ? x : invalid();
const quantity = range(0);
const count = (x: unknown) => Number.isSafeInteger(x) ? quantity(x) : invalid();
const point = (x: unknown) => fields({ lat: range(-90, 90), lon: range(-180, 180) }, x);

const header = {
  version: choice(1), source: text, timestamp_s: quantity, clock: choice('unix', 'simulation', 'media'),
  source_mode: choice('DEMO_FIXTURE', 'SUMO_SIMULATED', 'OFFLINE_VIDEO', 'SIMULATION', 'SIMULATOR_MOCK'),
};
const routes = { route_id: nullable(text), route_version: nullable(count) };
const shapes = {
  Mission: {
    mission_id: text, vehicle_id: text, status: text, origin: nullable(point),
    scene: nullable(point), hospital: nullable(point), eta_hospital_s: nullable(quantity),
  },
  Route: {
    ...routes, edge_ids: list(text), intersection_ids: list(text), geometry: list(list(point)),
    distance_m: nullable(quantity), eta_s: nullable(quantity),
  },
  Observation: {
    queue_m: nullable(quantity), speed_mps: nullable(quantity), occupancy_ratio: nullable(range(0, 1)),
  },
  SignalPlan: {
    ...routes, status: text, mission_id: nullable(text), active_nodes: list(text), route_edges: list(text),
  },
  Readiness: {
    state: choice('UNKNOWN', 'NOT_READY', 'PREPARING', 'READY', 'PARTIAL', 'BLOCKED', 'RELEASED'),
    valid_until_s: nullable(quantity),
  },
  Advisory: { zone: text, message: text, expires_at_s: nullable(quantity), sequence: nullable(count) },
  Snapshot: {
    mission_id: nullable(text), revision: nullable(count), sequence: nullable(count),
    event: choice('snapshot', 'mission', 'plan'), sim_time_s: nullable(quantity),
  },
};
type Kind = keyof typeof shapes;
export type ReviewRecord = {
  [K in Kind]: Fields<typeof header> & { kind: K } & Fields<typeof shapes[K]>
}[Kind];

export function readReviewRecord(input: unknown, previousSequence = 0): ReviewRecord {
  const kind = object(input).kind;
  if (typeof kind !== 'string' || !Object.prototype.hasOwnProperty.call(shapes, kind)) invalid();
  const row = fields({ ...header, kind: choice(kind), ...shapes[kind as Kind] }, input) as ReviewRecord;
  if (row.kind === 'Readiness' && row.state === 'READY' &&
      (row.valid_until_s === null || row.valid_until_s <= row.timestamp_s)) invalid();
  if (row.kind === 'Advisory' && (row.sequence === null) !== (row.expires_at_s === null)) invalid();
  if (row.kind === 'Advisory' && row.expires_at_s !== null &&
      (row.expires_at_s <= row.timestamp_s || row.source_mode !== 'SIMULATOR_MOCK' ||
       row.source !== 'DISPATCH_VMS' || row.sequence === null)) invalid();
  if (row.kind === 'Snapshot') {
    count(previousSequence);
    if (row.sequence === null) {
      if (previousSequence || row.event !== 'snapshot' || row.revision !== null || row.sim_time_s === null) invalid();
    } else if (row.source_mode !== 'SIMULATION' || !row.mission_id || row.revision === null || row.sim_time_s !== null ||
               row.sequence !== previousSequence + 1 || (row.event === 'snapshot') !== (previousSequence === 0)) invalid();
  }
  return row;
}
