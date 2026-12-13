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
  const { observed: o, simulated: s } = result;
  const { inputs, plan, runs } = s;
  return <>
    {o.fallback_reason && <p className="shadow-fallback">
      Replay fallback · {result.requested_source_id} · {o.fallback_reason}. Using the synthetic clip.
    </p>}
    <div className="shadow-columns">
      <section>
        <h4>Observed · {o.source_type}</h4>
        <strong>{o.source_id} · {o.mode}</strong>
        {o.preview_png && <img src={`data:image/png;base64,${o.preview_png}`} alt="Reviewed synthetic replay frame" />}
        <p>{o.state} · ROI count {o.count ?? 'UNKNOWN'} · {o.edge_id} ({o.direction})</p>
        {o.occupancy != null && <p>Occupancy {(o.occupancy*100).toFixed(1)}%</p>}
        {o.source_type === 'VIDEO' && o.flow_vph != null && <p>Flow {o.flow_vph} veh/h</p>}
        <p>{o.method} · Confidence {o.confidence == null ? 'Unscored' : `${(100*o.confidence).toFixed(1)}%`}</p>
        <small>{o.media_time_s == null ? `Captured ${o.captured_at}` : `Clip time ${o.media_time_s.toFixed(2)} s`} · Ingested {o.ingested_at} · {o.attribution}</small>
      </section>
      <section>
        <h4>Proposed plan · {plan.target}</h4>
        <strong>Điện Biên Phủ · {plan.signal_ids.length} signals</strong>
        <p>Arterial green per cycle</p>
        <b>{plan.baseline.arterial_s} s → {plan.v2.arterial_s} s</b>
        <p>Gateway {plan.gateway} · Feeder gate withheld</p>
        <p>Initial stock of {inputs.initial_cars} cars on {inputs.initial_edge}</p>
        <p>{inputs.arterial_arrivals} arrivals from a range of {inputs.arterial_arrivals_range.join('–')} in {inputs.horizon_s} s</p>
        <small>Only the load band transfers to this scenario. Vehicle positions and demand are synthetic.</small>
      </section>
      <section>
        <h4>Simulated · {s.mode}</h4>
        <strong>Ambulance arrival times</strong>
        <table>
          <thead><tr><th>Run</th><th>Scene</th><th>Hospital</th></tr></thead>
          <tbody>{(['baseline', 'v2'] as const).map(name => <tr key={name}>
            <th>{name === 'baseline' ? 'Baseline' : 'V2'}</th>
            <td>{runs[name].scene_s.toFixed(1)} s</td><td>{runs[name].arrival_s.toFixed(1)} s</td>
          </tr>)}</tbody>
        </table>
        <p>Seconds from simulation start · Seed {runs.baseline.seed}</p>
        <p>Emergency braking warnings · Baseline {runs.baseline.emergency_braking_warnings.length} / V2 {runs.v2.emergency_braking_warnings.length}</p>
        <small title={runs.baseline.demand_sha256}>Shared demand SHA-256 {runs.baseline.demand_sha256.slice(0,12)}…</small>
        <small>Completed {s.completed_at}</small>
      </section>
    </div>
  </>;
}

export function ShadowComparison({ url }: { url: string }) {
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

  return <section className="shadow-comparison" aria-label="Shadow comparison" aria-live="polite">
    <button disabled={pending} onClick={compare}>{pending ? 'Running two SUMO replays…' : 'Compare baseline and V2 in SUMO'}</button>
    {error && <p role="alert">{error}</p>}
    {result && <Results result={result} />}
  </section>;
}
