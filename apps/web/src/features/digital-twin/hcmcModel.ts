import proj4 from 'proj4';

export type XY = [number, number];
export type Approach = {
  edge: string;
  lanes: string[];
  links: number[];
  phases: [number, 'G' | 'y' | 'r'][];
};
export type Row = [number, number, number, number, number]; // fleet index, x, y, heading, m/s
export type Trace = { frames: Row[][]; fleet: string[]; ev: number; step: number };
export type Graph = {
  offset: XY;
  projection: string;
  lanes: { id: string; kind: string; width: number; shape: XY[] }[];
  junctions: XY[][];
  nodes: { id: string; name: string; center: XY; gate: XY; exit: XY; feeder: string; downstream: string; approaches: Approach[] }[];
  route: { id: string; shape: XY[] }[];
  stops: { scene: XY; hospital: XY };
};
export type CameraClip = {
  clip_sha256: string;
  source_id: string;
  mode: string;
  edge: string;
  roi_version: number;
  fps: number;
  frames: string[];
  attribution: string;
  review_date: string;
  imageSize: XY;
  samples: { frame: number; count: number; state: string }[];
  roi: { road_surface: XY[]; stop_line: XY[]; static_masks: XY[][] };
};
export type Twin = {
  graph: Graph;
  trace: Trace;
  camera: CameraClip;
  source: string;
  recorded: string;
  mode: string;
  program: string;
  anchor: string;
  reviewFrame: number;
  readiness?: Record<string, Evidence[]>;
  run: { scene_s: number; arrival_s: number; seed: number; trace_sha256: string };
};
export type Footprints = { projection: string; offset: XY; buildings: { id: string; ring: XY[] }[] };
export const colors = {
  Route: '#00e5ff',
  'Preparing / gating': '#ffb547',
  Blocked: '#ff5169',
  'Verified ready (simulation)': '#45e39a',
  Unknown: '#98a7bb',
};
export type Evidence = { state: string; source: string; observed: number; until: number };
export function statusColor(sample: Evidence | undefined, seconds: number) {
  if (!sample || sample.source !== 'SUMO' || !(sample.observed <= seconds && seconds < sample.until))
    return colors.Unknown;
  switch (sample.state) {
    case 'READY':
      return colors['Verified ready (simulation)'];
    case 'GATING':
    case 'PREPARING':
      return colors['Preparing / gating'];
    case 'BLOCKED':
      return colors.Blocked;
    default:
      return colors.Unknown;
  }
}

// SUMO east/north in metres → Three.js east/up/south, with the origin on the route.
export function local([x, y]: XY, origin: XY): XY {
  return [x - origin[0], origin[1] - y];
}
export function registration(graph: Graph) {
  const [x, y] = graph.route[0].shape[0];
  const last = graph.route[graph.route.length - 1].shape;
  const [x2, y2] = last[last.length - 1];
  const origin: XY = [(x + x2) / 2, (y + y2) / 2];
  const [dx, dy] = graph.offset;
  const projection = proj4('EPSG:4326', graph.projection);
  return {
    origin,
    worldToSumo: ([east, south]: XY): XY => [origin[0] + east, origin[1] - south],
    toWgs84: ([sx, sy]: XY): XY => projection.inverse([sx - dx, sy - dy]),
    fromWgs84: (lonLat: XY): XY => {
      const [e, n] = projection.forward(lonLat);
      return [e + dx, n + dy];
    },
  };
}

export function signalAt(approach: Approach, seconds: number) {
  if (!Number.isFinite(seconds) || seconds < 0) return undefined;
  let t = seconds % approach.phases.reduce((sum, [duration]) => sum + duration, 0);
  for (const [duration, state] of approach.phases) {
    if (t < duration) return state;
    t -= duration;
  }
}

export function lodFor(distanceSquared: number) {
  return distanceSquared <= 160 ** 2 ? 'detail' : 'simple';
}
export function yaw(angle: number) {
  // GLB noses face local +Z. SUMO measures clockwise from north.
  return ((180 - angle) * Math.PI) / 180;
}
export function sampleFrame(trace: Trace, seconds: number): Row[] {
  const tick = Math.max(0, seconds / trace.step);
  const index = Math.floor(tick);
  const current = trace.frames[index] ?? [];
  const blend = tick - index;
  const next = new Map(trace.frames[index + 1]?.map((row) => [row[0], row]));
  return current.map((row) => {
    const [id, x, y, a, v] = row;
    const b = next.get(id);
    if (!b) return row;
    // SUMO moves a parked EV off-lane in one tick. Never animate that as a high-speed turn.
    if (id === trace.ev && Math.hypot(b[1] - x, b[2] - y) > Math.max(v, b[4]) * trace.step + 2)
      return row;
    const delta = ((b[3] - a + 540) % 360) - 180;
    return [id, x + (b[1] - x) * blend, y + (b[2] - y) * blend, a + delta * blend, v + (b[4] - v) * blend];
  });
}
