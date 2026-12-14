import type { XY, CameraClip } from '../hcmcModel';

export type Track = { id: string; points: XY[]; times_s: number[]; radius_m: number };
export type Layer = {
  status: string; clock_s: number | null; tracks: Track[]; check_rmse_m: number | null;
  plane?: string; boundary?: XY[]; masks?: XY[][]; stop?: XY[];
};
export type Sample = {
  source: string; mode: string; clock: string; status: string; roi?: CameraClip['roi'];
  count?: number | null; occupancy?: number | null; confidence?: number | null;
  ground?: Layer;
};
export type Camera = { id: string; name: string; source_type: 'VIDEO' | 'SNAPSHOT'; allow_preview: boolean };
export type Packet = {
  source_id: string; source_type: string; status: string; mode: string; freshness: string;
  captured_at: string | null; fresh_for_s?: number; retry_after_s?: number; sample_after_ms?: number;
  coverage?: { status: string; geometry?: CameraClip['roi']; roi_version: number; calibration_version?: number };
  traffic_observation?: {
    source_id: string; roi_version: number; quality: string; quality_flags: string[];
    counts: Record<string, number> | null; occupancy_proxy: number | null; mean_confidence: number | null;
  };
  ground_layer?: Layer;
};

// The server budget is already reduced by the frame age. Include transport time
// and never compare an unsynchronised browser wall clock to the camera clock.
export function decode(camera: Camera, packet: Packet, elapsedMs: number) {
  const coverage = packet.coverage, obs = packet.traffic_observation, layer = packet.ground_layer;
  const sample: Sample = { source: camera.id, mode: 'AUTHORIZED_READ_ONLY', clock: '—', status: 'UNAVAILABLE' };
  const ttl = (packet.fresh_for_s ?? 0) * 1000 - elapsedMs;
  if (packet.source_id !== camera.id || packet.mode !== sample.mode || packet.source_type !== camera.source_type)
    return sample;
  const time = Date.parse(packet.captured_at ?? '');
  if (Number.isFinite(time)) sample.clock = new Date(time).toISOString();
  if (packet.freshness === 'STALE' || layer?.status === 'STALE' || (packet.freshness === 'FRESH' && ttl <= 0))
    return { ...sample, status: 'STALE' };
  if (obs?.quality_flags.includes('OCCLUDED') || layer?.status === 'OCCLUDED')
    return { ...sample, status: 'OCCLUDED' };
  if (!Number.isFinite(time) || !Number.isFinite(ttl) || ttl <= 0 || packet.freshness !== 'FRESH' ||
    !['OK', 'DUPLICATE'].includes(packet.status) || !coverage?.geometry || coverage.status === 'UNKNOWN' ||
    !obs || obs.source_id !== camera.id || obs.roi_version !== coverage.roi_version ||
    obs.quality !== 'USABLE' || obs.quality_flags.length) return sample;

  sample.roi = coverage.geometry;
  const counts = Object.values(obs.counts ?? {});
  sample.count = counts.length ? counts.reduce((a, b) => a + b, 0) : null;
  sample.confidence = obs.mean_confidence;
  sample.occupancy = obs.occupancy_proxy;
  sample.status = 'BLOCKED_DATA';
  if (camera.source_type === 'SNAPSHOT' || !camera.allow_preview) sample.status = 'AGGREGATE_ONLY';
  else if (coverage.status === 'METRIC' && coverage.calibration_version === coverage.roi_version &&
      layer && layer.clock_s != null && Math.abs(layer.clock_s * 1000 - time) < 1) {
    if (layer.status === 'WAITING') sample.status = 'WAITING';
    if (layer.status === 'TRACKING' && layer.plane === 'CAMERA_LOCAL_M' && layer.boundary?.length &&
        layer.tracks.every(track => track.id.startsWith(camera.id + '/') &&
          track.times_s.every((time,i) => Number.isFinite(time) && (!i ||
            (time > track.times_s[i-1] && time - track.times_s[i-1] <= 0.200001))) &&
          track.times_s[track.times_s.length - 1] === layer.clock_s && track.points.length >= 2 &&
          track.points.length === track.times_s.length && Number.isFinite(track.radius_m))) {
      sample.ground = layer;
      sample.status = layer.status;
    }
  }
  return sample;
}
