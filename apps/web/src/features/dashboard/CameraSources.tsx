import { useEffect, useState } from 'react';
import { Film, LockKeyhole, Radio, RefreshCw } from 'lucide-react';
import { API_BASE_URL } from '../../services/api';
import { ShadowComparison } from './ShadowComparison';

type FrameTimes = {
  captured_at: string | null; ingested_at: string; replay_frame: number | null; media_time_s: number | null;
};
type Health = {
  source_mode: string; reported_at: string; status: string; freshness: string;
  checked_at: string | null; last_successful_frame: FrameTimes | null;
  error: string | null; http_status: number | null; retry_after_s: number | null;
};
type Camera = {
  id: string; name: string; source_type: 'REPLAY' | 'VIDEO' | 'SNAPSHOT' | 'PORTAL_REFERENCE';
  rights_status: string; allow_preview: boolean; fallback_id: string | null; attribution: string;
  roi_version: number; coverage_status: string; health: Health; configuration_error: string | null;
};
type Point = [number, number];
type Traffic = {
  quality: 'USABLE' | 'UNKNOWN'; quality_flags: string[]; model_id: string; temporal_status: string;
  counts: Record<string, number> | null; occupancy_proxy: number | null; mean_confidence: number | null;
  speed_kmh: number | null; queue_length_m: number | null;
  boxes: { label: string; bbox: [number, number, number, number]; confidence: number }[] | null;
  trajectories: { track_id: number; points: [number, number, number][] }[] | null;
};
type Coverage = {
  roi_version: number; status: string; reason: string; edge_id: string | null; direction: string | null;
  image_size: Point | null; metric_model: { check_rmse_m: number } | null;
  geometry: { road_surface: Point[]; downstream: Point[]; stop_line: Point[]; static_masks: Point[][] } | null;
};
type Observation = {
  source_id: string; source_type: string; status: string; captured_at: string | null;
  ingested_at: string | null; freshness: string; preview_png?: string | null;
  fresh_for_s?: number; mode: string; replay_frame: number | null;
  coverage?: Coverage;
  traffic_observation?: Traffic;
  congestion?: {
    state: string; reason: string; freshness: string; threshold_reference: string | null;
    count: number | null; density_veh_per_100m2: number | null; visible_area_m2: number | null;
    smoothed_occupancy: number | null; confidence: number | null; flow_vph: number | null;
    speed_kmh: number | null; queue_length_m: number | null;
    switch_margin: number | null; uncertainty: string; occupancy_proxy: number | null;
  };
};
const endpoint = API_BASE_URL + '/api/v2/cameras';

function utc(value?: string | null) {
  return value ? new Date(value).toISOString().slice(0, 19).replace('T', ' ') + ' UTC' : '—';
}

function CameraHealth({ cameras, selected, select, check }: {
  cameras: Camera[]; selected: Camera; select: (id: string) => void; check: () => void;
}) {
  const health = selected.health;
  const last = health.last_successful_frame;
  return <section className="source-health" aria-label="Camera health">
    <header><strong>Source health</strong>
      <button onClick={check} title="Read status without requesting a frame"><RefreshCw size={13} /> Check status</button>
    </header>
    {selected.configuration_error && <p role="alert">Remote configuration unavailable. Replay only.</p>}
    {cameras.map(camera => {
      const h = camera.health;
      const blocked = h.status === 'BLOCKED_EXTERNAL';
      const Icon = blocked ? LockKeyhole : camera.source_type === 'REPLAY' ? Film : Radio;
      return <button className="source-row" key={camera.id} aria-pressed={selected.id === camera.id}
        onClick={() => select(camera.id)} data-tone={blocked ? 'blocked' : h.error ? 'error' : 'normal'}>
        <Icon size={16} aria-hidden />
        <span>{camera.name.replace(' (manifest candidate)', '')}
          <small>{camera.source_type === 'PORTAL_REFERENCE' ? 'Field candidate' : camera.source_type} · {camera.id}</small>
        </span>
        <b>{blocked ? 'BLOCKED' : h.status}</b>
      </button>;
    })}
    <dl>
      <dt>Source mode</dt><dd>{health.source_mode}</dd>
      <dt>Last check</dt><dd>{utc(health.checked_at)}</dd>
      <dt>Last successful frame</dt><dd>{last ? utc(last.ingested_at) : 'None'}</dd>
      {last?.captured_at && <><dt>Frame captured</dt><dd>{utc(last.captured_at)}</dd></>}
      {last?.replay_frame != null && <><dt>Replay position</dt>
        <dd>Frame {last.replay_frame} · {last.media_time_s?.toFixed(2)} s</dd></>}
      <dt>Freshness</dt><dd>{health.freshness}</dd>
      {health.error && <><dt>Issue</dt><dd>{health.error}{health.http_status && health.http_status >= 400 ? ' · HTTP ' + health.http_status : ''}</dd></>}
      {health.error && !!health.retry_after_s && <><dt>Retry delay at check</dt><dd>{health.retry_after_s} s</dd></>}
    </dl>
    <small>Reported {utc(health.reported_at)} · Check status reads metadata only.</small>
  </section>;
}

function FramePreview({ frame }: { frame: Observation }) {
  const [overlay, setOverlay] = useState(true);
  const [vehicles, setVehicles] = useState(true);
  const traffic = frame.traffic_observation;
  const geometry = frame.coverage?.geometry;
  const size = frame.coverage?.image_size;
  const coords = (points: Point[]) => points.map(([x,y]) => `${x + 0.5},${y + 0.5}`).join(' ');
  return <>
    <div className="camera-roi-preview">
      <img src={`data:image/png;base64,${frame.preview_png}`}
        alt={frame.source_type === 'REPLAY' ? 'Synthetic road replay frame' : 'Full-frame privacy-blurred camera preview'} />
      {overlay && geometry && size && <svg viewBox={`0 0 ${size[0]} ${size[1]}`} preserveAspectRatio="none"
        role="img" aria-label="Reviewed camera regions" strokeWidth={size[0] / 240} fillOpacity={0.22}>
        <polygon points={coords(geometry.road_surface)} fill="#36cbff" stroke="#36cbff" />
        <polygon points={coords(geometry.downstream)} fill="#5dec9f" stroke="#5dec9f" />
        {geometry.static_masks.map((mask, i) => <polygon key={i} points={coords(mask)} fill="#ea9cff" stroke="#ea9cff" />)}
        <polyline points={coords(geometry.stop_line)} fill="none" stroke="#ffd166" />
      </svg>}
      {vehicles && !!traffic?.boxes?.length && size && <svg viewBox={`0 0 ${size[0]} ${size[1]}`} preserveAspectRatio="none"
        role="img" aria-label="Vehicle detections">
        {traffic.boxes.map(({ bbox: [l,t,r,b], label, confidence }, i) =>
          <g key={i}>
            <rect x={l*size[0]} y={t*size[1]} width={(r-l)*size[0]} height={(b-t)*size[1]}
              fill="none" stroke="#ffbd5a" strokeWidth={size[0]/200} />
            <text x={l*size[0]} y={Math.max(t*size[1],size[0]/35)} fontSize={size[0]/35}
              fill="white" stroke="black" strokeWidth={size[0]/250} paintOrder="stroke">
              {label} {(100*confidence).toFixed(0)}%
            </text>
          </g>)}
        {traffic.trajectories?.map(path => <polyline key={path.track_id} fill="none" stroke="white"
          strokeWidth={size[0]/300} points={path.points.map(([,x,y]) => `${x*size[0]},${y*size[1]}`).join(' ')} />)}
      </svg>}
    </div>
    {geometry && <label><input type="checkbox" checked={overlay} onChange={e => setOverlay(e.target.checked)} /> Show ROI overlay</label>}
    {!!traffic?.boxes?.length && <label><input type="checkbox" checked={vehicles} onChange={e => setVehicles(e.target.checked)} /> Show vehicle detections</label>}
    {geometry && overlay && <small className="camera-roi-legend">
      <span>Road surface</span><span>Downstream</span><span>Static mask</span><span>Stop line</span>
    </small>}
  </>;
}

export function SourceInspector({readOnly=false,replayOnly=false}:{readOnly?:boolean;replayOnly?:boolean}={}) {
  const [loaded,setLoaded]=useState(false);
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [id, select] = useState('');
  const [result, setResult] = useState<Observation | null>(null);
  const [error, setError] = useState('');
  const [revision, refresh] = useState(0);
  const [healthRevision, recheck] = useState(0);
  const [catalogError, setCatalogError] = useState(false);
  const selected = cameras.find(camera => camera.id === id);
  const preview = selected?.allow_preview;
  const rights = selected?.rights_status;
  useEffect(() => {
    const controller = new AbortController();
    async function loadCatalog() {
      const res = await fetch(endpoint, { signal: controller.signal, cache: 'no-store' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const catalog: Camera[] = await res.json();
      const list=catalog.filter(item=>!replayOnly || item.source_type==='REPLAY');
      if (!controller.signal.aborted) {
        setCameras(list);
        setCatalogError(false);
        setLoaded(true);
        select(current => list.some(c => c.id === current) ? current :
          list.find(c => c.source_type === 'REPLAY')?.id || list[0]?.id || '');
      }
    }
    loadCatalog().catch(() => { if (!controller.signal.aborted) setCatalogError(true); });
    return () => controller.abort();
  }, [replayOnly, healthRevision]);
  useEffect(() => {
    setError('');
    setResult(null);
    if (!id || !rights || rights === 'BLOCKED_EXTERNAL') return;
    const controller = new AbortController();
    async function sample() {
      const res = await fetch(`${endpoint}/${encodeURIComponent(id)}/observation?include_preview=${preview}`,
        { signal: controller.signal, cache: 'no-store' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const value: Observation = await res.json();
      if (!controller.signal.aborted) setResult(value);
    }
    sample().catch(e => { if (!controller.signal.aborted) setError(String(e)); })
      .finally(() => { if (!controller.signal.aborted) recheck(v => v + 1); });
    return () => controller.abort();
  }, [id, rights, preview, revision]);
  const fallback = selected?.fallback_id || (selected?.source_type !== 'REPLAY' &&
    (selected?.health?.error || error) ? cameras.find(c => c.source_type === 'REPLAY')?.id : null);
  return <div className="camera-sources">
    {catalogError && <p role="alert">Camera status unavailable. <button onClick={() => recheck(v => v+1)}>Retry</button></p>}
    {!catalogError && !error && !selected && <p role="status">{loaded?'No approved sources available.':'Loading camera catalog…'}</p>}
    {!catalogError && selected?.health && <CameraHealth cameras={cameras} selected={selected} select={select} check={() => recheck(v => v + 1)} />}
    {selected && selected.rights_status!=='BLOCKED_EXTERNAL' && !result && !error && <p role="status">Loading observation…</p>}
    <label>Camera source <select value={id} onChange={e => select(e.target.value)}>
      {cameras.map(c => <option key={c.id} value={c.id}>{c.name} · {c.source_type}</option>)}
    </select></label>
    {selected && <small>{selected.attribution} · {selected.rights_status}</small>}
    {selected?.rights_status === 'BLOCKED_EXTERNAL' && <p>Congestion UNKNOWN · Camera access unavailable</p>}
    {selected && result?.source_id !== id && selected.roi_version > 0 && <small>ROI v{selected.roi_version} · {selected.coverage_status}</small>}
    {fallback && <button onClick={() => select(fallback)}>Open offline replay</button>}
    {selected && selected.rights_status !== 'BLOCKED_EXTERNAL' &&
      <button onClick={() => refresh(r => r + 1)}>Refresh observation</button>}
    {!readOnly && selected && <ShadowComparison key={`${id}-${revision}`} url={`${endpoint}/${encodeURIComponent(id)}/shadow`} />}
    {error && <p role="alert">{error}</p>}
    {!catalogError && selected && result?.source_id === id && result && selected.rights_status !== 'BLOCKED_EXTERNAL' &&
      <CameraSample frame={result} health={selected.health} />}
  </div>;
}

const reasons: Record<string, string> = {
  INSUFFICIENT_DETECTION_CONFIDENCE: 'Detection confidence is insufficient to assign a load band.',
  REVIEWED_OCCUPANCY_BANDS: 'Load band from smoothed road occupancy in the reviewed ROI.',
  NO_REVIEWED_LOAD_BANDS: 'This ROI and model have no reviewed occupancy thresholds.',
  FRESHNESS_UNKNOWN: 'The capture time is unavailable.',
  STALE: 'This frame has expired. Refresh the observation.',
  MODEL_RUNTIME_UNAVAILABLE: 'The detector runtime is unavailable on this server.',
  MODEL_UNAVAILABLE: 'The detector checkpoint is unavailable.',
  NO_REVIEWED_OBSERVATION: 'A usable frame with a reviewed ROI is required.',
};

function CameraSample({ frame, health }: { frame: Observation; health: Health }) {
  const [expired, setExpired] = useState(false);
  const { congestion: e, coverage: roi, traffic_observation: traffic } = frame;
  const replay = frame.source_type === 'REPLAY';
  useEffect(() => {
    setExpired(false);
    if (replay || frame.fresh_for_s == null) return;
    const timer = window.setTimeout(() => setExpired(true), frame.fresh_for_s * 1000);
    return () => window.clearTimeout(timer);
  }, [frame, replay]);
  const stale = expired || frame.freshness === 'STALE' || health.freshness === 'STALE';
  const unavailable = stale || !!health.error || !['OK', 'DUPLICATE'].includes(frame.status);
  const usable = !unavailable && traffic?.quality === 'USABLE' && roi && ['PROXY_ONLY', 'METRIC'].includes(roi.status) &&
    (replay ? e?.freshness === 'REPLAY_TIME' : frame.freshness === 'FRESH' && e?.freshness === 'FRESH');
  const calibrated = frame.source_type === 'VIDEO' && roi?.metric_model && traffic?.temporal_status === 'TRACKING';
  const state = usable && e ? e.state : 'UNKNOWN';
  const reason = stale ? 'STALE' : health.error || e?.reason || 'NO_REVIEWED_OBSERVATION';
  const percent = (value: number) => `${(value*100).toFixed(1)}%`;
  return <section className="camera-sample" aria-label="Camera congestion" aria-live="polite" data-state={state}>
    <header><strong>Congestion {state}</strong><small>{frame.source_type} · {stale ? 'STALE' : e?.freshness ?? frame.freshness}</small></header>
    <p>{reasons[reason] ?? reason}</p>
    <small>{frame.mode}{frame.replay_frame != null && ` · Frame ${frame.replay_frame}`}
      {frame.captured_at && ` · Captured ${utc(frame.captured_at)}`}</small>
    {roi && <small>{roi.roi_version > 0 && `ROI v${roi.roi_version} · `}{roi.status}
      {roi.edge_id ? ` · ${roi.edge_id} (${roi.direction})` : ` · ${roi.reason}`}
      {roi.metric_model && ` · Check RMSE ${roi.metric_model.check_rmse_m.toFixed(3)} m`}</small>}
    {!unavailable && frame.preview_png && <FramePreview frame={frame} />}
    <p>Quality {unavailable ? 'UNKNOWN' : traffic?.quality ?? 'UNKNOWN'} · {traffic?.model_id}
      {traffic?.quality_flags.map(flag => <span key={flag}> · {flag}</span>)}</p>
    {usable && e && <>
      <dl>
        {e.count != null && <><dt>Vehicles detected</dt><dd>{e.count}</dd></>}
        {e.occupancy_proxy != null && <><dt>Box occupancy proxy</dt><dd>{percent(e.occupancy_proxy)}</dd></>}
        {e.confidence != null && <><dt>Mean detection confidence</dt><dd>{percent(e.confidence)}</dd></>}
        {e.smoothed_occupancy != null && <><dt>Smoothed occupancy</dt><dd>{percent(e.smoothed_occupancy)}</dd></>}
        {e.switch_margin != null && <><dt>Distance to next switch</dt><dd>{(100*e.switch_margin).toFixed(1)} pp</dd></>}
        {roi?.metric_model && e.density_veh_per_100m2 != null && <><dt>Density</dt><dd>{e.density_veh_per_100m2.toFixed(2)} vehicles/100 m²</dd></>}
        {roi?.metric_model && e.visible_area_m2 != null && <><dt>Visible area</dt><dd>{e.visible_area_m2.toFixed(1)} m²</dd></>}
        {calibrated && e.speed_kmh != null && <><dt>Speed</dt><dd>{e.speed_kmh.toFixed(1)} km/h</dd></>}
        {calibrated && e.queue_length_m != null && <><dt>Queue</dt><dd>{e.queue_length_m.toFixed(1)} m</dd></>}
        {calibrated && e.flow_vph != null && <><dt>Stop-line flow</dt><dd>{e.flow_vph.toFixed(0)} vehicles/h</dd></>}
      </dl>
      {e.count === 0 && <small>No vehicles detected. The road may still be occupied.</small>}
      {traffic?.counts && !!e.count && <small>{Object.entries(traffic.counts).map(([name,count]) => `${name} ${count}`).join(' · ')}</small>}
      {e.uncertainty === 'NEAR_SWITCH' && <strong>Near a threshold. Small changes can switch the label.</strong>}
      {e.threshold_reference && <small>{e.threshold_reference}</small>}
    </>}
  </section>;
}

export function CameraSources() {
  const [open, setOpen] = useState(false);
  return <details className="camera-sources-panel" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Camera sources &amp; frame preview</summary>
    {open && <SourceInspector />}
  </details>;
}
