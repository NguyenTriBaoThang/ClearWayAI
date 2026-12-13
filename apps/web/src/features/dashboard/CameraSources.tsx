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
  coverage?: Coverage;
  traffic_observation?: Traffic;
  congestion?: {
    state: string; reason: string; freshness: string; threshold_reference: string | null;
    count: number | null; density_veh_per_100m2: number | null; visible_area_m2: number | null;
    smoothed_occupancy: number | null; confidence: number | null; flow_vph: number | null;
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
      {vehicles && traffic?.boxes && size && <svg viewBox={`0 0 ${size[0]} ${size[1]}`} preserveAspectRatio="none"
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
    {traffic?.boxes && <label><input type="checkbox" checked={vehicles} onChange={e => setVehicles(e.target.checked)} /> Show vehicle detections</label>}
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
    {selected && result?.source_id !== id && <small>ROI v{selected.roi_version ?? 0} · {selected.coverage_status ?? 'UNKNOWN'}</small>}
    {fallback && <button onClick={() => select(fallback)}>Open offline replay</button>}
    {selected && selected.rights_status !== 'BLOCKED_EXTERNAL' &&
      <button onClick={() => refresh(r => r + 1)}>Refresh observation</button>}
    {!readOnly && selected && <ShadowComparison key={`${id}-${revision}`} url={`${endpoint}/${encodeURIComponent(id)}/shadow`} />}
    {error && <p role="alert">{error}</p>}
    {!catalogError && result?.source_id === id && result && <div aria-live="polite">
      {selected?.health?.error && selected.health.status !== result.status ?
        <p role="status">Previous sample unavailable. Refresh the observation to check the source.</p> : <>
      <strong>Independent camera sample · {result.source_type} · {result.status}</strong>
      <p>Captured {result.captured_at ?? 'UNKNOWN'} · Ingested {result.ingested_at ?? 'UNKNOWN'} · Freshness {result.freshness}</p>
      {result.coverage && <p>ROI v{result.coverage.roi_version} · {result.coverage.status}
        {result.coverage.edge_id ? ` · ${result.coverage.edge_id} (${result.coverage.direction})` : ` · ${result.coverage.reason}`}
        {result.coverage.metric_model && ` · Check RMSE ${result.coverage.metric_model.check_rmse_m.toFixed(3)} m`}</p>}
      {result.preview_png && <FramePreview frame={result} />}
      {result.traffic_observation ? <TrafficReadout traffic={result.traffic_observation} /> : <p>Vehicle counts UNKNOWN · Quality UNKNOWN</p>}
      {result.congestion && <CongestionReadout estimate={result.congestion} />}
      </>}
    </div>}
  </div>;
}

const reasons: Record<string, string> = {
  INSUFFICIENT_DETECTION_CONFIDENCE: 'Detection confidence is insufficient to assign a load band.',
  REVIEWED_OCCUPANCY_BANDS: 'Load band from smoothed road occupancy in the reviewed ROI.',
  NO_REVIEWED_LOAD_BANDS: 'This ROI and model have no reviewed occupancy thresholds.',
  FRESHNESS_UNKNOWN: 'The capture time is unavailable.',
};

function CongestionReadout({ estimate: e }: { estimate: NonNullable<Observation['congestion']> }) {
  return <section aria-label="Camera congestion">
    <strong>Congestion {e.state}</strong>
    <p>{reasons[e.reason] ?? e.reason} · {e.freshness}</p>
    <p>Density {e.density_veh_per_100m2 == null ? 'UNKNOWN' : `${e.density_veh_per_100m2.toFixed(2)} vehicles/100 m²`}
      {e.visible_area_m2 == null ? ' · Surveyed road area unavailable' : ` · Visible area ${e.visible_area_m2.toFixed(1)} m²`}</p>
    <p>Smoothed occupancy {e.smoothed_occupancy == null ? 'UNKNOWN' : `${(100*e.smoothed_occupancy).toFixed(1)}%`}
      {' · '}Stop-line flow {e.flow_vph == null ? 'UNKNOWN' : `${e.flow_vph.toFixed(0)} vehicles/h`}</p>
    {e.threshold_reference && <small>{e.threshold_reference}</small>}
  </section>;
}

function TrafficReadout({ traffic }: { traffic: Traffic }) {
  const percent = (value: number | null) => value === null ? 'UNKNOWN' : `${(value*100).toFixed(1)}%`;
  return <section aria-label="Vehicle perception">
    <strong>{traffic.model_id} · {traffic.quality}</strong>
    {traffic.quality_flags.length > 0 && <p>{traffic.quality_flags.join(' · ')}</p>}
    <p>{traffic.counts ? Object.entries(traffic.counts).map(([name,count]) => `${name} ${count}`).join(' · ') : 'Vehicle counts UNKNOWN'}</p>
    <p>Road occupancy proxy {percent(traffic.occupancy_proxy)} · Mean detection confidence {percent(traffic.mean_confidence)}</p>
    <p>{traffic.temporal_status} · Speed {traffic.speed_kmh == null ? 'UNKNOWN' : `${traffic.speed_kmh.toFixed(1)} km/h`} · Queue {traffic.queue_length_m == null ? 'UNKNOWN' : `${traffic.queue_length_m.toFixed(1)} m`}</p>
  </section>;
}

export function CameraSources() {
  const [open, setOpen] = useState(false);
  return <details className="camera-sources-panel" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Camera sources &amp; frame preview</summary>
    {open && <SourceInspector />}
  </details>;
}
