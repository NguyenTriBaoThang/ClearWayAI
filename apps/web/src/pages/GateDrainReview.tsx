import { useTranslation } from '@/i18n/Language';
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
const readable = (reason: string) => reason.toLowerCase().replace(/_/g, ' ');

export function GateDrainReview() {
  const tr = useTranslation();
  const describe = (plan: Plan) =>
    tr('Gate') + ' ' + plan.defer_turn_s + ' s · ' + tr('Drain') + ' +' + plan.extend_drain_s + ' s';
  function decisionNote(d: Decision) {
    if (d.selected) return tr('Proposed') + ' · ' + describe(d.selected);
    const first = d.candidates[0]?.rejected;
    return first && d.candidates.every(c => c.rejected === first)
      ? tr('Blocked') + ' · ' + tr(readable(first))
      : tr(readable(d.reason)) + ' · ' + tr('See safety checks');
  }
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
    <section aria-label={tr('Gate and drain replay')}>
      <div className="work-title">
        <h2>{tr('Gate and drain replay')}</h2>
        <a href={reportUrl} download="gate-drain.json">{tr('Download decision log')}</a>
      </div>
      <div className="work-actions">
        <label>{tr('Exit profile')}{' '}
          <select value={profile} onChange={e => setProfile(e.target.value)}>
            <option value="clear_exit">{tr('Clear exit')}</option>
            <option value="early_discharge">{tr('Early discharge')}</option>
            <option value="busy_exit">{tr('Busy exit')}</option>
          </select>
        </label>
        <label>{tr('Arrival forecast')}{' '}
          <select value={band} onChange={e => setBand(e.target.value)}>
            <option value="narrow">64–66 s</option>
            <option value="wide">60–70 s</option>
          </select>
        </label>
        <label>{tr('Seed')}{' '}
          <select value={seed} onChange={e => setSeed(Number(e.target.value))}>
            {[94, 95, 96].map(s => <option key={s}>{s}</option>)}
          </select>
        </label>
      </div>
      {report === undefined ? <p role="status">{tr('Loading recorded runs…')}</p> :
        !report || !rolling || !paired ? <p role="alert">{tr('Matched SUMO results unavailable.')}</p> : (
        <>
          <small>{report.sumo_version} {tr('· Replay')} {report.from_sim_s}–{report.until_sim_s} s ·
            {' '}{rolling.completed} {tr('vehicles · Actual side arrival 65 s · Lower scores are better')}</small>
          <div className="work-table" tabIndex={0}>
            <table aria-label={tr('Matched policy results')}>
              <thead><tr>
                <th>{tr('Policy')}</th><th>{tr('Score')}</th><th>{tr('EV delay')}</th><th>{tr('Civilian delay')}</th>
                <th>{tr('Side P95')}</th><th>{tr('Spillback')}</th><th>{tr('Switches')}</th><th>{tr('Recovery')}</th>
              </tr></thead>
              <tbody>
                {group.map(({ policy, measured: m, gate_s, extra_drain_s }) => (
                  <tr key={policy}>
                    <th>{tr(policyNames[policy])}<br /><small>{tr('Gate')} {gate_s} {tr('s · Drain +')}{extra_drain_s} s</small></th>
                    <td>{m.score.toFixed(2)}</td>
                    <td>{m.ev_delay_s} s</td><td>{m.civilian_delay_vehicle_s} {tr('veh·s')}</td>
                    <td>{m.side_p95_wait_s} s</td><td>{m.spillback_lane_s} {tr('lane·s')}</td>
                    <td>{m.transitions}</td><td>{m.recovery_s} s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="work-stats" aria-live="polite">
            {rolling.decisions.map(d => (
              <div key={d.at_sim_s}>
                {d.at_sim_s} {tr('s · Applied decision')}
                <b>{d.committed ? describe(d.committed) : tr('Keep existing program')}</b>
                {decisionNote(d)}
              </div>
            ))}
          </div>
          <details key={profile + band + seed}>
            <summary>{tr('Candidate scores and safety checks')}</summary>
            {rolling.decisions.map(d => (
              <div key={d.at_sim_s} className="work-row">
                <strong>{d.at_sim_s} s</strong>
                <div>
                  {d.candidates.map(c => (
                    <p key={c.plan.defer_turn_s + ':' + c.plan.extend_drain_s}>{describe(c.plan)} · {c.rejected
                      ? tr('Rejected · ') + tr(readable(c.rejected))
                      : tr('Worst score ') + c.worst_score?.toFixed(2)}</p>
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
