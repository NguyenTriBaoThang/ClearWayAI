import { useEffect, useState } from 'react';
import reportUrl from '../../../../simulation/experiments/rolling_gate_drain_results.json?url';

type Plan = { extend_drain_s: number; defer_turn_s: number };
type Decision = {
  at_sim_s: number;
  selected: Plan | null;
  committed: Plan | null;
  reason: string;
  candidates: { plan: Plan; rejected: string | null; worst_score?: number }[];
};
type Run = {
  profile: string;
  band: string;
  seed: number;
  policy: string;
  gate_s: number;
  extra_drain_s: number;
  completed: number;
  demand_sha256: string;
  decisions: Decision[];
  measured: {
    ev_delay_s: number;
    civilian_delay_vehicle_s: number;
    side_p95_wait_s: number;
    spillback_lane_s: number;
    transitions: number;
    recovery_s: number;
    score: number;
  };
};
type Report = {
  sumo_version: string;
  from_sim_s: number;
  until_sim_s: number;
  runs: Run[];
};

const policyNames: Record<string, string> = {
  no_gating: 'No gate',
  fixed_gating: 'Fixed gate',
  rolling: 'Rolling horizon',
};
const describe = (plan: Plan) => 'Gate ' + plan.defer_turn_s + ' s · Drain +' + plan.extend_drain_s + ' s';
const readable = (reason: string) => reason.toLowerCase().replace(/_/g, ' ');
function decisionNote(d: Decision) {
  if (d.selected) return 'Proposed · ' + describe(d.selected);
  const first = d.candidates[0]?.rejected;
  return first && d.candidates.every(c => c.rejected === first)
    ? 'Blocked · ' + readable(first)
    : readable(d.reason) + ' · See safety checks';
}

export function GateDrainReview() {
  const [profile, setProfile] = useState('clear_exit');
  const [seed, setSeed] = useState(94);
  const [band, setBand] = useState('narrow');
  const [report, setReport] = useState<Report | null>();
  useEffect(() => {
    const controller = new AbortController();
    fetch(reportUrl, { signal: controller.signal })
      .then(response => response.json())
      .then(data => setReport(data?.mode === 'ISOLATED_SUMO' && Array.isArray(data.runs) ? data : null))
      .catch(() => { if (!controller.signal.aborted) setReport(null); });
    return () => controller.abort();
  }, []);
  const group = report?.runs.filter(r => r.profile === profile && r.seed === seed && r.band === band) ?? [];
  const rolling = group.find(r => r.policy === 'rolling');
  const paired = group.length === 3 && Object.keys(policyNames).every(p => group.some(r => r.policy === p))
    && group.every(r => r.demand_sha256 === rolling?.demand_sha256);
  return (
    <section aria-label="Gate and drain replay">
      <div className="work-title">
        <h2>Gate and drain replay</h2>
        <a href={reportUrl} download="gate-drain.json">Download decision log</a>
      </div>
      <div className="work-actions">
        <label>Exit profile{' '}
          <select value={profile} onChange={e => setProfile(e.target.value)}>
            <option value="clear_exit">Clear exit</option>
            <option value="early_discharge">Early discharge</option>
            <option value="busy_exit">Busy exit</option>
          </select>
        </label>
        <label>Arrival forecast{' '}
          <select value={band} onChange={e => setBand(e.target.value)}>
            <option value="narrow">64–66 s</option>
            <option value="wide">60–70 s</option>
          </select>
        </label>
        <label>Seed{' '}
          <select value={seed} onChange={e => setSeed(Number(e.target.value))}>
            {[94, 95, 96].map(s => <option key={s}>{s}</option>)}
          </select>
        </label>
      </div>
      {report === undefined ? <p role="status">Loading recorded runs…</p> :
        !report || !rolling || !paired ? <p role="alert">Matched SUMO results unavailable.</p> : (
        <>
          <small>{report.sumo_version} · Replay {report.from_sim_s}–{report.until_sim_s} s ·
            {' '}{rolling.completed} vehicles · Actual side arrival 65 s · Lower scores are better</small>
          <div className="work-table" tabIndex={0}>
            <table aria-label="Matched policy results">
              <thead><tr>
                <th>Policy</th><th>Score</th><th>EV delay</th><th>Civilian delay</th>
                <th>Side P95</th><th>Spillback</th><th>Switches</th><th>Recovery</th>
              </tr></thead>
              <tbody>
                {group.map(({ policy, measured: m, gate_s, extra_drain_s }) => (
                  <tr key={policy}>
                    <th>{policyNames[policy]}<br /><small>Gate {gate_s} s · Drain +{extra_drain_s} s</small></th>
                    <td>{m.score.toFixed(2)}</td>
                    <td>{m.ev_delay_s} s</td><td>{m.civilian_delay_vehicle_s} veh·s</td>
                    <td>{m.side_p95_wait_s} s</td><td>{m.spillback_lane_s} lane·s</td>
                    <td>{m.transitions}</td><td>{m.recovery_s} s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="work-stats" aria-live="polite">
            {rolling.decisions.map(d => (
              <div key={d.at_sim_s}>
                {d.at_sim_s} s · Applied decision
                <b>{d.committed ? describe(d.committed) : 'Keep existing program'}</b>
                {decisionNote(d)}
              </div>
            ))}
          </div>
          <details key={profile + band + seed}>
            <summary>Candidate scores and safety checks</summary>
            {rolling.decisions.map(d => (
              <div key={d.at_sim_s} className="work-row">
                <strong>{d.at_sim_s} s</strong>
                <div>
                  {d.candidates.map(c => (
                    <p key={describe(c.plan)}>{describe(c.plan)} · {c.rejected
                      ? 'Rejected · ' + readable(c.rejected)
                      : 'Worst score ' + c.worst_score?.toFixed(2)}</p>
                  ))}
                </div>
              </div>
            ))}
          </details>
        </>
      )}
    </section>
  );
}
