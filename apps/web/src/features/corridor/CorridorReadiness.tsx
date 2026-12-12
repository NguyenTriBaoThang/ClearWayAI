import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';

type Assessment = {
  route_version: number; as_of: number; mode: string; state: string; valid_until: number | null;
  handover: { action: string } | null;
  segments: { edge_id: string; state: string; reason: string; source: string | null; observed_at: number | null }[];
};

export function CorridorReadiness() {
  const [id, setId] = useState('');
  const [mission, setMission] = useState('');
  const [result, setResult] = useState<Assessment | null>(null);
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (!mission) return;
    const controller = new AbortController();
    let poll: number;
    let expiry: number;
    async function refresh() {
      const started = performance.now();
      try {
        const response = await fetch(`${API_BASE_URL}/api/v2/corridor/readiness/${encodeURIComponent(mission)}`, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4000)]), cache: 'no-store',
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const snapshot: Assessment = await response.json();
        if (controller.signal.aborted) return;
        window.clearTimeout(expiry);
        const remaining = snapshot.valid_until == null ? Infinity :
          (snapshot.valid_until - snapshot.as_of) * 1000 - (performance.now() - started);
        const expire = () => { setResult(null); setMessage('Evidence expired.'); };
        if (remaining <= 0) expire();
        else {
          setResult(snapshot);
          setMessage('');
          if (Number.isFinite(remaining)) expiry = window.setTimeout(expire, remaining);
        }
      } catch {
        if (!controller.signal.aborted) {
          window.clearTimeout(expiry);
          setResult(null);
          setMessage('Readiness feed unavailable.');
        }
      } finally {
        if (!controller.signal.aborted) poll = window.setTimeout(refresh, 1000);
      }
    }
    void refresh();
    return () => { controller.abort(); window.clearTimeout(poll); window.clearTimeout(expiry); };
  }, [mission]);

  return <details className="corridor-storage">
    <summary>Corridor readiness and handover</summary>
    <form onSubmit={event => {
      event.preventDefault();
      if (id.trim() !== mission) { setResult(null); setMessage('Loading observations…'); setMission(id.trim()); }
    }}>
      <label>Dispatch mission ID <input required value={id} onChange={event => setId(event.target.value)} /></label>
      <button className="corridor-route-button" disabled={!id.trim()}>Monitor readiness</button>
    </form>
    {mission && <p role="status">{mission} · Corridor <strong>{result?.state ?? 'UNKNOWN'}</strong> {message}</p>}
    {result && <>
      <p>{result.mode} · Route v{result.route_version} · {new Date(result.as_of * 1000).toISOString()}</p>
      {result.handover && <p>Handover proposed for operator review until {new Date(result.valid_until! * 1000).toISOString()}.</p>}
      <div className="corridor-storage-table"><table>
        <thead><tr><th>Directed segment</th><th>Readiness</th><th>Reason</th><th>Source</th><th>Observed (UTC)</th></tr></thead>
        <tbody>{result.segments.map(row => <tr key={row.edge_id}>
          <td>{row.edge_id}</td><td>{row.state}</td><td>{row.reason.replace(/_/g, ' ')}</td>
          <td>{row.source ?? 'Unknown'}</td><td>{row.observed_at == null ? 'Unknown' : new Date(row.observed_at * 1000).toISOString().slice(11, 19)}</td>
        </tr>)}</tbody>
      </table></div>
    </>}
  </details>;
}
