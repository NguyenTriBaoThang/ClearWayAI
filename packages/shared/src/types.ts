/**
 * ClearWayAI Core Shared Domain Types and Enums
 */

export type OperationalMode =
  | 'SIMULATION'
  | 'OFFLINE_VIDEO'
  | 'SHADOW_ADVISORY'
  | 'AUTHORIZED_PILOT';

export type DataProvenance =
  | 'DEMO_FIXTURE'
  | 'SUMO_SIMULATED'
  | 'OFFLINE_VIDEO'
  | 'SHADOW_ADVISORY'
  | 'LIVE_CONNECTED';

export type ModuleLifecycleStatus =
  | 'PLANNED'
  | 'IN_PROGRESS'
  | 'IMPLEMENTED'
  | 'VERIFIED';

export type HardwareDeviceStatus = 'UNAVAILABLE' | 'SIMULATED' | 'CONNECTED';

export interface SystemStatus {
  status: 'operational' | 'degraded' | 'offline';
  mode: OperationalMode;
  simulation_only: boolean;
  public_signal_control_permitted: boolean;
  data_provenance: DataProvenance;
  demo_mode_enabled: boolean;
  modules: {
    simulation: ModuleLifecycleStatus;
    ai_clearance: ModuleLifecycleStatus;
    traffic_signals: ModuleLifecycleStatus;
    digital_twin: ModuleLifecycleStatus;
    v2x_telemetry: HardwareDeviceStatus;
    hardware_bridge: ModuleLifecycleStatus;
  };
  active_scenario: string;
  timestamp: string;
  message: string;
}

export type VehicleClass =
  | 'motorcycle'
  | 'passenger_car'
  | 'suv'
  | 'bus'
  | 'truck'
  | 'emergency_ambulance'
  | 'emergency_fire';

export interface VehicleState {
  id: string;
  vehicle_class: VehicleClass;
  x: number;
  y: number;
  z?: number;
  heading: number;
  speed_kmh: number;
  current_lane_id: string;
  is_priority_vehicle: boolean;
  mission_id?: string;
  provenance: DataProvenance;
}

export interface SignalApproachTiming {
  approach: string;
  red_s: number;
  yellow_s: number;
  green_s: number;
  cycle_s: number;
  split_pct: number;
  current_phase: 'red' | 'yellow' | 'green';
}

export interface SignalState {
  intersection_id: string;
  intersection_name: string;
  cycle_time_s: number;
  current_phase_name: string;
  next_phase_name: string;
  approaches: SignalApproachTiming[];
  provenance: DataProvenance;
}

export interface HardwareStatus {
  network_id: string;
  obu_vehicles_online: number;
  obu_pct: number;
  rsu_online: number;
  rsu_pct: number;
  edge_controllers_online: number;
  signal_controllers_online: number;
  v2x_status: 'Active' | 'Degraded' | 'Offline' | 'Simulated';
  latency_ms: number;
  packet_loss_pct: number;
  provenance: DataProvenance;
}

export interface EmergencyMission {
  mission_id: string;
  vehicle_id: string;
  vehicle_type: 'ambulance' | 'firetruck';
  target_facility: string;
  eta_hospital_min: number;
  status: 'ACTIVE' | 'STANDBY' | 'COMPLETED' | 'CANCELLED';
  corridor_intersections: string[];
  provenance: DataProvenance;
}

export interface TrafficAnalytics {
  intersection_id: string;
  performance_index: number;
  throughput_pct_change: number;
  avg_delay_pct_change: number;
  stops_per_veh_pct_change: number;
  occupancy_pct: number;
  avg_speed_kmh: number;
  avg_queue_m: number;
  backlog_m: number;
  provenance: DataProvenance;
}

// ============================================================================
// ClearWayAI 2.0 Shared Dispatch Mission Schemas (T62)
// ============================================================================

export type DispatchMissionStatusV2 =
  | 'RECEIVED'
  | 'PLANNED'
  | 'PREPARING'
  | 'READY'
  | 'PARTIAL'
  | 'PASSING'
  | 'ON_SCENE'
  | 'RECOVERY'
  | 'CLOSED'
  | 'CANCELLED'
  | 'BLOCKED';

export type MissionLegV2 = 'DISPATCH_TO_SCENE' | 'SCENE_TO_HOSPITAL';

export interface GeoPointV2 {
  lat: number;
  lon: number;
  label?: string;
}

export interface MissionAuditEventV2 {
  timestamp: number;
  actor: string;
  event_type: string;
  from_status: string | null;
  to_status: string;
  leg: MissionLegV2;
  reason: string;
  metadata?: Record<string, unknown>;
}

export interface SimulatedGPSPointV2 {
  lat: number;
  lon: number;
  speed_kmh: number;
  heading_deg: number;
  timestamp: number;
  source: string;
  mode: string;
}

export interface DispatchMissionV2 {
  mission_id: string;
  vehicle_id: string;
  origin: GeoPointV2;
  scene: GeoPointV2;
  hospital: GeoPointV2 | null;
  status: DispatchMissionStatusV2;
  current_leg: MissionLegV2;
  route_version: number;
  mode: OperationalMode | string;
  source: string;
  created_at: number;
  updated_at: number;
  expires_at: number;
  is_expired: boolean;
  patient_picked_up: boolean;
  real_actuator_permitted: false;
  idempotency_key: string | null;
  current_gps: SimulatedGPSPointV2 | null;
  audit_trail: MissionAuditEventV2[];
}

// ============================================================================
// ClearWayAI 2.0 Shared GIS Routing & Map Matching Schemas (T63)
// ============================================================================

export interface RouteStepV2 {
  step_index: number;
  edge_id: string;
  sumo_edge_id: string | null;
  street_name: string;
  distance_m: number;
  duration_sec: number;
  instruction: string;
  has_traffic_signal: boolean;
  has_camera: boolean;
}

export interface RouteResultV2 {
  route_id: string;
  route_version: number;
  route_source: string;
  attribution: string;
  timestamp: number;
  quality: 'HIGH' | 'DEGRADED' | 'UNAVAILABLE';
  distance_m: number;
  free_flow_eta_sec: number;
  edge_ids: string[];
  sumo_edge_ids: string[];
  steps: RouteStepV2[];
  geojson: {
    type: 'FeatureCollection';
    features: Array<{
      type: 'Feature';
      properties: Record<string, unknown>;
      geometry: {
        type: 'LineString';
        coordinates: Array<[number, number]>;
      };
    }>;
  };
  alternatives: Array<{
    edge_ids: string[];
    distance_m: number;
    free_flow_eta_sec: number;
  }>;
  warnings: string[];
}

export interface MapMatchPointResultV2 {
  raw_lat: number;
  raw_lon: number;
  snapped_lat: number;
  snapped_lon: number;
  matched_edge_id: string;
  matched_street_name: string;
  offset_m: number;
  on_route: boolean;
  heading_aligned: boolean;
}

