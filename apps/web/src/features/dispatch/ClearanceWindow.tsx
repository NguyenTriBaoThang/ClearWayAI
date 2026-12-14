import { useTranslation } from '@/i18n/Language';
import { useEffect, useState } from 'react';
import { Timer } from 'lucide-react';
import { requestJSON } from '../../services/api';

type WindowResult = {
  decision: 'WAIT' | 'DUE' | 'UNKNOWN';
  trigger_in_s: number | null;
  buffer_s: number;
  eta: { lower_s: number; upper_s: number };
  clearance: {
    reason: string;
    lower_s: number | null;
    upper_s: number | null;
    point_s: number | null;
    confidence: { level: number; calibration_seeds: number } | null;
    explanation: {
      initial_count: number;
      motorcycles: number;
      phase_delay_s: number;
      startup_s: number;
      car_service_s: number;
      motorcycle_service_s: number;
      radius_s: number;
    } | null;
  };
};

const reasons: Record<string, string> = {
  CENSORED_PLAN: 'This plan exceeded 32 s in earlier simulations. No deadline issued.',
  OUT_OF_DOMAIN: 'Traffic observations are outside the training range. No deadline issued.',
  NO_FINITE_BOUND: 'Insufficient calibration data for this coverage target.',
  OUTSIDE_HORIZON: 'The upper bound exceeds the 32 s observation window.',
  CALIBRATION_UNAVAILABLE: 'Model or calibration checks failed.',
};

export function ClearanceWindow() {
  const tr = useTranslation();
  const [seed, setSeed] = useState(92031);
  const [coverage, setCoverage] = useState(90);
  const [plan, setPlan] = useState('24/34');
  const [spread, setSpread] = useState(5);
  const [answer, setAnswer] = useState<{ key: string; data?: WindowResult }>();
  const [gate, green] = plan.split('/').map(Number);
  const key = JSON.stringify({
    source: 'SUMO', link: '408246393#5', as_of_s: 8, replay_seed: seed,
    gate_hold_s: gate, drain_green_s: green, coverage_pct: coverage,
    eta_lower_s: 30 - spread, eta_upper_s: 30 + spread, buffer_s: 3,
  });
  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => {
      controller.abort();
      setAnswer({ key });
    }, 15000);
    requestJSON<WindowResult>('/api/v2/dispatch/clearance-window', JSON.parse(key), controller.signal)
      .then(data => { if (!controller.signal.aborted) setAnswer({ key, data }); })
      .catch(() => { if (!controller.signal.aborted) setAnswer({ key }); })
      .finally(() => clearTimeout(timeout));
    return () => { controller.abort(); clearTimeout(timeout); };
  }, [key]);
  const result = answer?.key === key ? answer.data : undefined;
  const c = result?.clearance;
  const x = c?.explanation;
  return (
    <section className="dc-panel dc-window" aria-label={tr('Clearance forecast')}>
      <div className="dc-line">
        <h2><Timer size={17} /> {tr('Clearance forecast')}</h2>
        <small>{tr('SUMO replay · 8 s · Read only')}</small>
      </div>
      <p>{tr('Điện Biên Phủ · Link 408246393#5. Independent of the mission and camera feed.')}</p>
      <div className="dc-window-inputs">
        <label>{tr('Scenario seed')}
          <select value={seed} onChange={e => setSeed(Number(e.target.value))}>
            {Array.from({ length: 20 }, (_, i) => <option key={i}>{92031 + i}</option>)}
          </select>
        </label>
        <label>{tr('Gate hold / drain green')}
          <select value={plan} onChange={e => setPlan(e.target.value)}>
            {['0/16','0/34','24/16','24/34'].map(p => <option key={p} value={p}>{p.replace('/', ' s / ')} s</option>)}
          </select>
        </label>
        <label>{tr('Target coverage')}
          <select value={coverage} onChange={e => setCoverage(Number(e.target.value))}>
            {[80,90,95].map(n => <option key={n} value={n}>{n}%</option>)}
          </select>
        </label>
        <label>{tr('Scenario ETA')}
          <select value={spread} onChange={e => setSpread(Number(e.target.value))}>
            {[2,5,10,15].map(n => <option key={n} value={n}>{30-n}–{30+n} s</option>)}
          </select>
        </label>
      </div>
      <div aria-live="polite">
        {answer?.key !== key ? <p>{tr('Computing window…')}</p> : !result || !c ?
          <p role="alert">{tr('Forecast unavailable. No deadline issued.')}</p> :
          result.trigger_in_s == null || !x || !c.confidence || c.lower_s == null || c.upper_s == null ?
            <p className="dc-warn"><strong>{tr('Unknown ·')} </strong>{tr(reasons[c.reason] ?? c.reason)}</p> :
            <>
              <div className="dc-window-values">
                <div><small>{tr('Clearance interval')}</small><b>{c.lower_s.toFixed(2)}–{c.upper_s.toFixed(2)} s</b></div>
                <div><small>{tr('Preparation deadline')}</small><b>{result.trigger_in_s <= 0 ?
                  tr('Due now') : tr('In ') + result.trigger_in_s.toFixed(2) + ' s'}</b></div>
              </div>
              <p>{tr('Earliest ETA')} {result.eta.lower_s} {tr('s − upper clearance')} {c.upper_s.toFixed(2)} {tr('s − buffer')} {result.buffer_s} s = {result.trigger_in_s.toFixed(2)} s</p>
              <p>{Math.round(c.confidence.level*100)}{tr('% target coverage across comparable simulations. Calibration used')} {c.confidence.calibration_seeds} {tr('seeds. This is not the probability of clearing this link.')}</p>
              <details>
                <summary>{tr('Why this interval?')}</summary>
                <p>{x.initial_count} {tr('vehicles including')} {x.motorcycles} {tr('motorcycles. The discharge estimate includes')}
                  {' '}{x.phase_delay_s.toFixed(2)} {tr('s waiting for green,')} {x.startup_s.toFixed(2)} {tr('s startup,')}
                  {' '}{x.car_service_s.toFixed(2)} {tr('s for cars and')} {x.motorcycle_service_s.toFixed(2)} {tr('s for motorcycles.')}</p>
                <p>{tr('Estimate')} {c.point_s?.toFixed(2)} {tr('s · Conformal margin ±')}{x.radius_s.toFixed(2)} s</p>
              </details>
            </>}
      </div>
    </section>
  );
}
