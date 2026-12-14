import { useTranslation } from '@/i18n/Language';
import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';

type Turn = {
  from_edge: string; to_edge: string; action: string; reason: string;
  receiving_car_equivalents: number | null; queue_forecast_vehicles: number | null;
  window_end: number | null;
};
type Plan = {
  mission_id: string; route_version: number; as_of: number; status: string; mode: string;
  edges: { downstream: Turn | null }[];
};

export function DownstreamStorage() {
  const tr = useTranslation();
  const [id, setId] = useState('');
  const [request, setRequest] = useState<{ id: string } | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!request) return;
    const controller = new AbortController();
    async function load(missionId: string) {
      const url = `${API_BASE_URL}/api/v2/dispatch/missions/${encodeURIComponent(missionId)}/plan`;
      const response = await fetch(url, { signal: controller.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const result: Plan = await response.json();
      if (!controller.signal.aborted) setPlan(result);
    }
    load(request.id).catch(err => { if (!controller.signal.aborted) setError(String(err)); });
    return () => controller.abort();
  }, [request]);
  const turns = plan?.edges.flatMap(edge => edge.downstream ? [edge.downstream] : []) ?? [];
  return <details className="corridor-storage">
    <summary>{tr('Downstream storage forecast')}</summary>
    <form onSubmit={event => {
      event.preventDefault();
      setPlan(null); setError(''); setRequest({ id: id.trim() });
    }}>
      <label>{tr('Dispatch mission ID')} <input required value={id} onChange={event => setId(event.target.value)} /></label>
      <button className="corridor-route-button" disabled={!id.trim()}>{tr('Load snapshot')}</button>
    </form>
    {error && <p role="alert">{tr('Storage forecast unavailable (')}{tr(error)}).</p>}
    {request && !plan && !error && <p role="status">{tr('Loading forecast…')}</p>}
    {plan && <>
      <p>{plan.mission_id} {tr('· Route v')}{plan.route_version} · {tr(plan.status)} · {tr(plan.mode)} · {new Date(plan.as_of * 1000).toISOString()}</p>
      {turns.length ? <div className="corridor-storage-table"><table>
        <thead><tr><th>{tr('Movement')}</th><th>{tr('Receiving space (car equivalents)')}</th><th>{tr('Forecast queue (vehicles)')}</th><th>{tr('Forecast until (UTC)')}</th><th>{tr('Assessment at snapshot')}</th></tr></thead>
        <tbody>{turns.map(turn => <tr key={turn.from_edge}>
          <td>{turn.from_edge} → {turn.to_edge}</td><td>{turn.receiving_car_equivalents?.toFixed(2) ?? 'Unknown'}</td>
          <td>{tr(turn.queue_forecast_vehicles ?? 'Unknown')}</td><td>{turn.window_end == null ? tr('Unknown') : new Date(turn.window_end * 1000).toISOString().slice(11, 19)}</td>
          <td>{tr(turn.action.replace(/_/g, ' '))} · {tr(turn.reason.replace(/_/g, ' '))}</td>
        </tr>)}</tbody>
      </table></div> : <p>{tr('No active route movements.')}</p>}
    </>}
  </details>;
}
