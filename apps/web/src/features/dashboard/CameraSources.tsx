import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';

type Camera = {
  id: string; name: string; source_type: 'REPLAY' | 'VIDEO' | 'SNAPSHOT' | 'PORTAL_REFERENCE';
  rights_status: string; allow_preview: boolean; fallback_id: string | null; attribution: string;
  roi_version: number; coverage_status: string;
};
type Point = [number, number];
type Coverage = {
  roi_version: number; status: string; reason: string; edge_id: string | null; direction: string | null;
  image_size: Point | null; metric_model: { check_rmse_m: number } | null;
  geometry: { road_surface: Point[]; downstream: Point[]; stop_line: Point[]; static_masks: Point[][] } | null;
};
type Observation = {
  source_id: string; source_type: string; status: string; captured_at: string | null;
  ingested_at: string | null; freshness: string; preview_png?: string | null;
  coverage?: Coverage;
};
const endpoint = API_BASE_URL + '/api/v2/cameras';

function FramePreview({ frame }: { frame: Observation }) {
  const [overlay, setOverlay] = useState(true);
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
    </div>
    {geometry && <label><input type="checkbox" checked={overlay} onChange={e => setOverlay(e.target.checked)} /> Show ROI overlay</label>}
    {geometry && overlay && <small className="camera-roi-legend">
      <span>Road surface</span><span>Downstream</span><span>Static mask</span><span>Stop line</span>
    </small>}
  </>;
}

function SourceInspector() {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [id, select] = useState('');
  const [result, setResult] = useState<Observation | null>(null);
  const [error, setError] = useState('');
  const [revision, refresh] = useState(0);
  const selected = cameras.find(camera => camera.id === id);
  useEffect(() => {
    const controller = new AbortController();
    async function loadCatalog() {
      const res = await fetch(endpoint, { signal: controller.signal });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const list: Camera[] = await res.json();
      if (!controller.signal.aborted) {
        setCameras(list);
        select(list.find(c => c.source_type === 'REPLAY')?.id || list[0]?.id || '');
      }
    }
    loadCatalog().catch(e => { if (!controller.signal.aborted) setError(String(e)); });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    setError('');
    setResult(null);
    if (!selected || selected.rights_status === 'BLOCKED_EXTERNAL') return;
    const controller = new AbortController();
    async function sample(camera: Camera) {
      const res = await fetch(`${endpoint}/${encodeURIComponent(camera.id)}/observation?include_preview=${camera.allow_preview}`,
        { signal: controller.signal, cache: 'no-store' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const value: Observation = await res.json();
      if (!controller.signal.aborted) setResult(value);
    }
    sample(selected).catch(e => { if (!controller.signal.aborted) setError(String(e)); });
    return () => controller.abort();
  }, [selected, revision]);
  return <div className="camera-sources">
    <label>Camera source <select value={id} onChange={e => select(e.target.value)}>
      {cameras.map(c => <option key={c.id} value={c.id}>{c.name} · {c.source_type}</option>)}
    </select></label>
    {selected && <small>{selected.attribution} · {selected.rights_status}</small>}
    {selected && result?.source_id !== id && <small>ROI v{selected.roi_version ?? 0} · {selected.coverage_status ?? 'UNKNOWN'}</small>}
    {selected?.fallback_id && <button onClick={() => select(selected.fallback_id!)}>Open offline replay</button>}
    {selected && selected.rights_status !== 'BLOCKED_EXTERNAL' &&
      <button onClick={() => refresh(r => r + 1)}>Refresh observation</button>}
    {error && <p role="alert">{error}</p>}
    {result?.source_id === id && result && <div aria-live="polite">
      <strong>{result.source_type} · {result.status}</strong>
      <p>Captured {result.captured_at ?? 'UNKNOWN'} · Ingested {result.ingested_at ?? 'UNKNOWN'} · Freshness {result.freshness}</p>
      {result.coverage && <p>ROI v{result.coverage.roi_version} · {result.coverage.status}
        {result.coverage.edge_id ? ` · ${result.coverage.edge_id} (${result.coverage.direction})` : ` · ${result.coverage.reason}`}
        {result.coverage.metric_model && ` · Check RMSE ${result.coverage.metric_model.check_rmse_m.toFixed(3)} m`}</p>}
      {result.preview_png && <FramePreview frame={result} />}
    </div>}
  </div>;
}

export function CameraSources() {
  const [open, setOpen] = useState(false);
  return <details className="camera-sources-panel" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>Camera sources &amp; frame preview</summary>
    {open && <SourceInspector />}
  </details>;
}
