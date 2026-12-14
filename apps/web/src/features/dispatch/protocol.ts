export type Mode = 'OBSERVE' | 'REPLAY' | 'SIMULATION';
export type Point = { lat: number; lon: number };
export type Junction = Point & { id: string; label: string };
export type Catalog = {
  mode: Mode;
  simulation_allowed: boolean;
  operator_configured: boolean;
  instance_id: string;
  source: string;
  as_of: number;
  nodes: Junction[];
  vehicles: string[];
  edges: Record<string, [number, number][]>;
  attribution: string;
};
export type Edge = {
  edge_id: string;
  state: string;
  reason: string;
  eta_lower_s: number | null;
  eta_upper_s: number | null;
  eta_basis: string | null;
  clearance: { upper_s: number | null; model?: string; reason: string } | null;
  downstream: { action: string; reason: string } | null;
};
export type Mission = {
  mission_id: string;
  vehicle_id: string;
  status: string;
  current_leg: string;
  origin: Point;
  scene: Point;
  hospital: Point | null;
  hospital_unavailable: boolean;
  source: string;
  current_gps: (Point & { source: string; timestamp: number }) | null;
  audit_trail: { event_type: string; timestamp: number; to_status: string; actor: string; reason: string }[];
};
type RouteEstimate = { edge_ids: string[]; eta_s: number; lower_s: number; upper_s: number };
export type Snapshot = {
  route_review?: {
    as_of: number;
    start: string;
    pending: boolean;
    reason: string;
    current: RouteEstimate | null;
    proposed: RouteEstimate | null;
  } | null;
  mission: Mission;
  revision: number;
  mode: 'SIMULATION';
  as_of: number;
  source: string;
  lock_until: number | null;
  plan: {
    watchdog?: {
      fault: string | null;
      gps: 'SIMULATED' | 'UNKNOWN';
      evidence: 'SIMULATED' | 'UNKNOWN';
      cameras: Record<string, 'OBSERVED' | 'REPLAY' | 'UNKNOWN'>;
    };
    scene_zone: {
      node_id: string;
      hospital_node: string | null;
      unavailable_nodes: string[];
      stop: Point & { radius_m: number; mock_permitted: boolean };
      fix: string;
      approach: string[];
      egress: string[];
      route_access: string[];
      dwell_s: number | null;
      pickup_at: number | null;
      legs: {
        departed_at: number | null;
        arrived_at: number | null;
        travel_s: number | null;
        reroutes: number | null;
      }[];
    };
    route_id: string;
    route_version: number;
    route_edges: string[];
    status: string;
    edges: Edge[];
    link_recovery: { passed_edges: string[]; remaining_edges: string[]; reason: string };
    inflow_gate: { action: string; reason: string };
    readiness: {
      state: string;
      reason?: string;
      valid_until: number | null;
      segments: { edge_id: string; state: string; reason: string }[];
    };
  };
};
export type Packet = { version: number; event: string; sequence: number; data: Snapshot };

export function validPacket(p: Packet, prev: number, mid: string) {
  return (
    p?.version === 1 &&
    p.sequence === prev + 1 &&
    (prev === 0 ? p.event === 'snapshot' : ['plan', 'mission'].includes(p.event)) &&
    p.data?.mission?.mission_id === mid &&
    p.data.mode === 'SIMULATION' &&
    Number.isFinite(p.data.as_of) &&
    Number.isInteger(p.data.revision) &&
    p.data.revision === p.data.mission.audit_trail?.length &&
    !!p.data.plan
  );
}
export function newest(current: Snapshot | null, next: Snapshot) {
  if (
    current?.mission.mission_id === next.mission.mission_id &&
    (next.revision < current.revision || (next.revision === current.revision && next.as_of < current.as_of))
  )
    return current;
  return next;
}
export function seconds(v: number | null | undefined) {
  return v == null || !Number.isFinite(v) ? 'Unknown' : v.toFixed(1) + ' s';
}
export function eta(row?: Edge) {
  return row?.eta_lower_s == null || row.eta_upper_s == null
    ? 'Unknown'
    : Math.floor(row.eta_lower_s) + '–' + Math.ceil(row.eta_upper_s) + ' s';
}
export function coordinates(text: string): Point {
  const values = text.split(',').map((x) => x.trim());
  if (values.length !== 2 || values.some((v) => !v || !Number.isFinite(Number(v))))
    throw Error('Use latitude, longitude for each point.');
  const [lat, lon] = values.map(Number);
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) throw Error('Check coordinate order and WGS84 bounds.');
  return { lat, lon };
}
export const clock = (stamp: number) => new Date(stamp * 1000).toLocaleTimeString('en-GB', { hour12: false });
export const words = (value: string) => value.replace(/_/g, ' ').toLowerCase();
export function phase(m: Mission) {
  if (m.status === 'CANCELLED') return 'Cancelled';
  if (m.status === 'CLOSED') return 'Closed';
  if (m.status === 'RECOVERY') return 'Recovery';
  if (m.status === 'ON_SCENE') return 'On scene';
  if (m.current_leg === 'SCENE_TO_HOSPITAL') return 'To hospital';
  return m.status === 'PLANNED' ? 'Dispatched' : 'To scene';
}
