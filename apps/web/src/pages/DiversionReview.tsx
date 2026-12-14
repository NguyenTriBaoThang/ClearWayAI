import { useTranslation } from '@/i18n/Language';
import { useState } from 'react';
import data from '../../../../simulation/experiments/diversion_results.json';

const feeder = '#ffcc69';
const parallel = '#6fe2b0';

export function DiversionReview() {
  const tr = useTranslation();
  const [seed, setSeed] = useState(data.runs[0].seed);
  const [share, setShare] = useState(0);
  const rows = data.runs.filter(r => r.seed === seed);
  const selected = rows.find(r => r.compliance_pct === share);
  const base = rows.find(r => r.compliance_pct === 0);
  const review = data.advisory;
  const forecast = review.scenarios.find(s => s.compliance_pct === share);
  if (!selected || !base || !forecast || !rows.every(r => r.demand_sha256 === base.demand_sha256)) {
    return <section role="alert">{tr('Matched diversion results unavailable.')}</section>;
  }
  const change = selected.network_delay_vehicle_s - base.network_delay_vehicle_s;
  return (
    <section aria-label={tr('Feeder and diversion replay')}>
      <div className="work-title">
        <h2>{tr('Feeder and diversion replay')}</h2>
        <label>{tr('Demand seed')}{' '}
          <select value={seed} onChange={e => setSeed(Number(e.target.value))}>
            {[...new Set(data.runs.map(r => r.seed))].map(s => <option key={s}>{s}</option>)}
          </select>
        </label>
      </div>
      <small>{tr(data.sumo_version)} {tr('· Recorded')} {data.from_sim_s}–{data.until_sim_s} s · {selected.finished} {tr('trips')}
        {' '}{tr('· Pre-trip advice at 0 s · Simulation only')}</small>
      <div className="work-actions" role="group" aria-label={tr('Diversion compliance')}>
        <span>{tr('Drivers following advice')}</span>
        {rows.map(r => <button key={r.compliance_pct} aria-pressed={share === r.compliance_pct}
          onClick={() => setShare(r.compliance_pct)}>{r.compliance_pct}%</button>)}
      </div>
      <svg viewBox="0 0 580 150" role="img" aria-label={tr('Simulated fork and parallel route')}
        style={{ width: '100%', maxWidth: 720, margin: 'auto', background: '#09152a', borderRadius: 10 }}>
        <g fill="none" strokeWidth="5" strokeLinecap="round">
          <path stroke="#86a2c6" d="M22 76H87 M490 76H558" />
          <path stroke={feeder} d="M87 76Q100 46 130 46H450Q480 46 490 76" />
          <path stroke={parallel} d="M87 76Q100 106 130 106H450Q480 106 490 76" />
          <path stroke="#7fd8ff" d="M176 31V59" />
        </g>
        <g textAnchor="middle" fontSize="15" fontWeight="600">
          <text x="290" y="25" fill={feeder}>{tr('Feeder ·')} {4 - selected.diverted} {tr('of 4 stay')}</text>
          <text x="290" y="82" fill="#c7def8">{tr('Gate at A ·')} {selected.gate_s} s</text>
          <text x="290" y="135" fill={parallel}>{tr('Parallel route ·')} {selected.diverted} {tr('of 4 divert')}</text>
        </g>
      </svg>
      <p>{tr('Replay decision ·')} <strong style={{ color: parallel }}>{tr(review.reason.toLowerCase())}</strong>
        {' '}{tr('· Feeder risk')} {tr(review.risk.toLowerCase())} · {forecast.parallel_remaining} {tr('spare places after diversion')}
        {' '}{tr('· Pre-trip estimate expires at')} {review.expires_at} s.</p>
      <div className="work-stats" aria-live="polite">
        <div>{tr('Network delay')}<b>{selected.network_delay_vehicle_s.toFixed(2)} {tr('veh·s')}</b></div>
        <div>{tr('Change from 0%')}<b>{change > 0 ? '+' : ''}{change.toFixed(2)} {tr('veh·s')}</b></div>
        <div>{tr('Feeder stopped time')}<b style={{ color: feeder }}>{selected.feeder_queue.vehicle_s} {tr('veh·s')}</b></div>
        <div>{tr('Parallel stopped time')}<b style={{ color: parallel }}>{selected.parallel_queue.vehicle_s} {tr('veh·s')}</b></div>
      </div>
      <div className="work-table" tabIndex={0}>
        <table aria-label={tr('Diversion outcomes')}>
          <thead><tr><th>{tr('Share')}</th><th>{tr('Network delay')}</th><th>{tr('Feeder peak')}</th>
            <th>{tr('Parallel peak')}</th><th>{tr('Side P95')}</th><th>{tr('EV delay')}</th></tr></thead>
          <tbody>{rows.map(r => <tr key={r.compliance_pct}
            style={{ background: share === r.compliance_pct ? '#17405c' : undefined }}>
            <th>{r.compliance_pct}%</th><td>{r.network_delay_vehicle_s.toFixed(2)} {tr('veh·s')}</td>
            <td>{r.feeder_queue.peak} {tr('vehicles')}</td><td>{r.parallel_queue.peak} {tr('vehicles')}</td>
            <td>{r.side_p95_wait_s} s</td><td>{r.ev_delay_s} s</td>
          </tr>)}</tbody>
        </table>
      </div>
      <small>{tr('Only four trips can switch routes. Stopped time counts vehicles below 0.1 m/s. Network delay includes departure delay and time lost in traffic across all trips.')}</small>
    </section>
  );
}
