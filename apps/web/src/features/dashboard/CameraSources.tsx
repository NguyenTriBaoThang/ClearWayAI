import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';

type Camera = {
  id: string; name: string; source_type: 'REPLAY' | 'VIDEO' | 'SNAPSHOT' | 'PORTAL_REFERENCE';
  rights_status: string; allow_preview: boolean; fallback_id: string | null; attribution: string;
};
type Observation = {
  source_id: string; source_type: string; status: string; captured_at: string | null;
  ingested_at: string | null; freshness: string; preview_png?: string | null;
};
const endpoint = API_BASE_URL + '/api/v2/cameras';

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
    {selected?.fallback_id && <button onClick={() => select(selected.fallback_id!)}>Open offline replay</button>}
    {selected && selected.rights_status !== 'BLOCKED_EXTERNAL' &&
      <button onClick={() => refresh(r => r + 1)}>Refresh observation</button>}
    {error && <p role="alert">{error}</p>}
    {result?.source_id === id && result && <div aria-live="polite">
      <strong>{result.source_type} · {result.status}</strong>
      <p>Captured {result.captured_at ?? 'UNKNOWN'} · Ingested {result.ingested_at ?? 'UNKNOWN'} · Freshness {result.freshness}</p>
      {result.preview_png && <img width={192} src={`data:image/png;base64,${result.preview_png}`}
        alt={result.source_type === 'REPLAY' ? 'Synthetic road replay frame' : 'Full-frame privacy-blurred camera preview'} />}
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
