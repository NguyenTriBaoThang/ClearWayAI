import { useTranslation } from '@/i18n/Language';
import { useEffect, useRef, useState } from 'react';

type Run = {
  seed: number; scene_s: number; arrival_s: number;
  emergency_braking_warnings: string[]; demand_sha256: string;
};
type Comparison = {
  requested_source_id: string;
  observed: {
    source_id: string; source_type: string; mode: string; method: string;
    fallback_reason: string | null; preview_png?: string; attribution: string;
    captured_at: string | null; ingested_at: string; media_time_s: number | null;
    state: string; count: number | null; confidence: number | null;
    flow_vph: number | null; occupancy: number | null; edge_id: string; direction: string;
  };
  simulated: {
    mode: string; completed_at: string;
    inputs: { arterial_arrivals_range: number[]; horizon_s: number; arterial_arrivals: number;
      initial_edge: string; initial_cars: number };
    plan: { baseline: { arterial_s: number }; v2: { arterial_s: number };
      signal_ids: string[]; gateway: string; target: string };
    runs: { baseline: Run; v2: Run };
  };
};

function Results({ result }: { result: Comparison }) {
  const tr = useTranslation();
  const { observed: o, simulated: s } = result;
  const { inputs, plan, runs } = s;
  return <>
    {o.fallback_reason && <p className="shadow-fallback">
      {tr('Replay fallback ·')} {result.requested_source_id} · {tr(o.fallback_reason)}{tr('. Using the synthetic clip.')}
    </p>}
    <div className="shadow-columns">
      <section>
        <h4>{tr('Observed ·')} {tr(o.source_type)}</h4>
        <strong>{o.source_id} · {tr(o.mode)}</strong>
        {o.preview_png && <img src={`data:image/png;base64,${o.preview_png}`} alt={tr('Reviewed synthetic replay frame')} />}
        <p>{tr(o.state)} {tr('· ROI count')} {tr(o.count ?? 'UNKNOWN')} · {o.edge_id} ({tr(o.direction)})</p>
        {o.occupancy != null && <p>{tr('Occupancy')} {(o.occupancy*100).toFixed(1)}%</p>}
        {o.source_type === 'VIDEO' && o.flow_vph != null && <p>{tr('Flow')} {o.flow_vph} {tr('veh/h')}</p>}
        <p>{tr(o.method)} {tr('· Confidence')} {o.confidence == null ? tr('Unscored') : `${(100*o.confidence).toFixed(1)}%`}</p>
        <small>{o.media_time_s == null ? `${tr('Captured')} ${o.captured_at}` : `${tr('Clip time')} ${o.media_time_s.toFixed(2)} s`} {tr('· Ingested')} {o.ingested_at} · {o.attribution}</small>
      </section>
      <section>
        <h4>{tr('Proposed plan ·')} {tr(plan.target)}</h4>
        <strong>Điện Biên Phủ · {plan.signal_ids.length} {tr('signals')}</strong>
        <p>{tr('Arterial green per cycle')}</p>
        <b>{plan.baseline.arterial_s} s → {plan.v2.arterial_s} s</b>
        <p>{tr('Gateway')} {tr(plan.gateway)} {tr('· Feeder gate withheld')}</p>
        <p>{tr('Initial stock of')} {inputs.initial_cars} {tr('cars on')} {inputs.initial_edge}</p>
        <p>{inputs.arterial_arrivals} {tr('arrivals from a range of')} {inputs.arterial_arrivals_range.join('–')} {tr('in')} {inputs.horizon_s} s</p>
        <small>{tr('Only the load band transfers to this scenario. Vehicle positions and demand are synthetic.')}</small>
      </section>
      <section>
        <h4>{tr('Simulated ·')} {tr(s.mode)}</h4>
        <strong>{tr('Ambulance arrival times')}</strong>
        <table>
          <thead><tr><th>{tr('Run')}</th><th>{tr('Scene')}</th><th>{tr('Hospital')}</th></tr></thead>
          <tbody>{(['baseline', 'v2'] as const).map(name => <tr key={name}>
            <th>{name === 'baseline' ? tr('Baseline') : 'V2'}</th>
            <td>{runs[name].scene_s.toFixed(1)} s</td><td>{runs[name].arrival_s.toFixed(1)} s</td>
          </tr>)}</tbody>
        </table>
        <p>{tr('Seconds from simulation start · Seed')} {runs.baseline.seed}</p>
        <p>{tr('Emergency braking warnings · Baseline')} {runs.baseline.emergency_braking_warnings.length} / V2 {runs.v2.emergency_braking_warnings.length}</p>
        <small title={tr(runs.baseline.demand_sha256)}>{tr('Shared demand SHA-256')} {runs.baseline.demand_sha256.slice(0,12)}…</small>
        <small>{tr('Completed')} {s.completed_at}</small>
      </section>
    </div>
  </>;
}

export function ShadowComparison({ url }: { url: string }) {
  const tr = useTranslation();
  const [result, setResult] = useState<Comparison | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function compare() {
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setResult(null);
    setError('');
    try {
      const response = await fetch(url, { method: 'POST', signal: controller.signal, cache: 'no-store' });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `HTTP ${response.status}`);
      setResult(body);
    } catch (e) {
      if (!controller.signal.aborted) setError(String(e));
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return <section className="shadow-comparison" aria-label={tr('Shadow comparison')} aria-live="polite">
    <button disabled={pending} onClick={compare}>{pending ? tr('Running two SUMO replays…') : tr('Compare baseline and V2 in SUMO')}</button>
    {error && <p role="alert">{tr(error)}</p>}
    {result && <Results result={result} />}
  </section>;
}
