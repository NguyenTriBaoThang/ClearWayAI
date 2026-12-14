import { useState } from 'react';
import { Link } from 'react-router-dom';
import gate from '../../../../simulation/experiments/inflow_gate_results.json';
import { API_BASE_URL } from '../services/api';
import { ShadowComparison } from '../features/dashboard/ShadowComparison';
import { GateDrainReview } from './GateDrainReview';
import { DiversionReview } from './DiversionReview';

export const ExperimentsPage = () => {
  const [scenario, setScenario] = useState('all');
  const rows = gate.runs.filter((r) => scenario === 'all' || r.scenario === scenario);
  return (
    <div className="workspace">
      <div className="work-title">
        <div>
          <small>Isolated SUMO · simulation only</small>
          <h1>Experiments</h1>
        </div>
        <Link to="/digital-twin?view=SPLIT_COMPARISON">Open split 3D demo →</Link>
      </div>
      <section>
        <h2>Điện Biên Phủ · Paired replay</h2>
        <p>
          Run the baseline and shadow V2 with one seed and matched demand. Uses the reviewed synthetic clip
          and requires SUMO and netconvert on the API host.
        </p>
        <ShadowComparison url={API_BASE_URL + '/api/v2/cameras/clearway-road-replay/shadow'} />
        <Link to="/digital-twin">Inspect the recorded V2 run in 3D →</Link>
      </section>
      <GateDrainReview />
      <DiversionReview />
      <section>
        <div className="work-title">
          <h2>Feeder gate comparison</h2>
          <select
            aria-label="Discharge window"
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
          >
            <option value="all">All windows</option>
            <option value="short_drain">Short · 20 s</option>
            <option value="sustained_drain">Sustained · 45 s</option>
          </select>
        </div>
        <p>
          Recorded runs · {gate.sumo_version} · simulation time {gate.from_sim_s}–{gate.until_sim_s} s.
          Stopped time on link A → B is measured in vehicle-seconds. The last column shows the longest feeder
          wait with gating.
        </p>
        <div className="work-table">
          <table>
            <thead>
              <tr>
                <th>Window</th>
                <th>Seed</th>
                <th>Drain only</th>
                <th>Drain + gate</th>
                <th>Change</th>
                <th>Wait</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const a = r.drain_only.link_stopped_vehicle_s,
                  b = r.drain_and_gate.link_stopped_vehicle_s;
                return (
                  <tr key={r.scenario + r.seed}>
                    <th>{r.scenario === 'short_drain' ? '20 s' : '45 s'}</th>
                    <td>{r.seed}</td>
                    <td>{a}</td>
                    <td>{b}</td>
                    <td>{(b - a).toFixed(1)}</td>
                    <td>{r.drain_and_gate.max_side_wait_s} s</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <small>Source · simulation/experiments/inflow_gate_results.json</small>
        <a
          download="gate-runs.json"
          href={
            'data:application/json;charset=utf-8,' +
            encodeURIComponent(JSON.stringify({ ...gate, runs: rows }, null, 2))
          }
        >
          Download selected pairs
        </a>
      </section>
    </div>
  );
};
