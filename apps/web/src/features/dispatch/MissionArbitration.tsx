import { useTranslation } from '@/i18n/Language';
import { useEffect, useRef, useState } from 'react';
import { GitMerge, Timer, ShieldCheck } from 'lucide-react';
import { clock, words, type Catalog } from './protocol';
import { operatorKey, signedDispatch } from './transport';

const fleet = [
  { vehicle: 'AMB-115', approach: 'WEST', priority: 2, expires_s: 90, cancelled: false },
  { vehicle: 'AMB-339', approach: 'WEST', priority: 2, expires_s: 90, cancelled: false },
  { vehicle: 'FIRE-01', approach: 'SOUTH', priority: 2, expires_s: 90, cancelled: false },
];
type Entry = (typeof fleet)[number];
type Result = {
  status: string;
  reason: string;
  as_of: number;
  proposal_id?: string;
  valid_until?: number;
  max_wait_s: number;
  conflicts: { vehicles: string[]; reason: string }[];
  slots: {
    vehicle: string;
    segments: string[];
    start_s: number;
    end_s: number;
    dimensions_m: { length: number; width: number; height: number };
  }[];
  observed?: {
    trips: { vehicle: string; delay_s: number; entered_s: number }[];
    max_delay_s: number;
    delay_gap_s: number;
    collisions: number;
    overlaps: number;
    verified_tls_steps: number;
  };
};

export function MissionArbitration({ config }: { config: Catalog }) {
  const tr = useTranslation();
  const [entries, setEntries] = useState(fleet);
  const [count, setCount] = useState(3);
  const [limit, setLimit] = useState(60);
  const [result, setResult] = useState<Result>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [expired, setExpired] = useState(false);
  const key = useRef<CryptoKey | null>(null);
  const secret = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!result?.valid_until) return;
    const timer = setTimeout(() => setExpired(true), Math.max(0, result.valid_until * 1000 - Date.now()));
    return () => clearTimeout(timer);
  }, [result]);

  function reset() {
    setResult(undefined);
    setError('');
    setExpired(false);
  }
  function update(index: number, change: Partial<Entry>) {
    reset();
    setEntries(entries.map((e, i) => (index === i ? { ...e, ...change } : e)));
  }
  async function submit(approve: boolean) {
    if (busy || (approve && (!result?.proposal_id || expired))) return;
    setBusy(true);
    setError('');
    try {
      const signing = key.current ?? (await operatorKey(secret.current?.value ?? ''));
      const next = await signedDispatch<Result>(
        signing,
        config.instance_id,
        approve ? '/arbitration/approve' : '/arbitration/review',
        approve
          ? { proposal_id: result?.proposal_id }
          : { requests: entries.slice(0, count), max_wait_s: limit },
      );
      key.current = signing;
      if (secret.current) secret.current.value = '';
      setExpired(false);
      setResult(next);
    } catch (e) {
      key.current = null;
      setResult(undefined);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  const observed = result?.observed;
  const last = result?.slots[result.slots.length - 1]?.end_s ?? 0;
  const horizon = Math.max(20, Math.ceil(last / 10) * 10);
  return (
    <div className="dc-grid dc-batch">
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <GitMerge size={17} /> {tr('Arrival requests')}
          </h2>
          <div className="dc-modes">
            {[2, 3].map((n) => (
              <button
                key={n}
                disabled={busy}
                aria-pressed={count === n}
                onClick={() => {
                  reset();
                  setCount(n);
                }}
              >
                {n} {tr('vehicles')}
              </button>
            ))}
          </div>
        </div>
        <p>
          {tr('Simultaneous requests at 0 s. Set the priority under your exercise rules. Tier 1 goes first when feasible.')}
        </p>
        {entries.slice(0, count).map((e, i) => (
          <fieldset key={e.vehicle} disabled={busy}>
            <legend>{e.vehicle}</legend>
            <label>
              {tr('Approach')}
              <select
                disabled={e.cancelled}
                value={e.approach}
                onChange={(ev) => update(i, { approach: ev.target.value })}
              >
                {['WEST', 'EAST', 'SOUTH', 'NORTH'].map((a) => (
                  <option key={a} value={a}>
                    {tr(a)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {tr('Tier')}
              <select
                disabled={e.cancelled}
                value={e.priority}
                onChange={(ev) => update(i, { priority: +ev.target.value })}
              >
                {[1, 2, 3].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <label>
              {tr('TTL (s)')}
              <input
                disabled={e.cancelled}
                type="number"
                min={0}
                max={300}
                value={e.expires_s}
                onChange={(ev) => update(i, { expires_s: +ev.target.value })}
              />
            </label>
            <label className="dc-check">
              <input
                type="checkbox"
                checked={e.cancelled}
                onChange={(ev) => update(i, { cancelled: ev.target.checked })}
              />{' '}
              {tr('Cancel request')}
            </label>
            {(e.cancelled || !e.expires_s) && (
              <small className="dc-warn">{e.cancelled ? tr('Cancelled') : tr('Expired')}</small>
            )}
          </fieldset>
        ))}
        <label>
          {tr('Maximum wait for service (0–60 s)')}
          <input
            disabled={busy}
            type="number"
            min={0}
            max={60}
            value={limit}
            onChange={(ev) => {
              reset();
              setLimit(+ev.target.value);
            }}
          />
        </label>
        {!key.current && (
          <label>
            {tr('Demo operator key')}
            <input type="password" autoComplete="off" ref={secret} placeholder={tr('Session only · HMAC')} />
          </label>
        )}
        {!config.operator_configured && (
          <p className="dc-warn">{tr('Configure CLEARWAY_DEMO_OPERATOR_KEY on the API host to review schedules.')}</p>
        )}
        <button
          className="dc-go"
          disabled={busy || !config.operator_configured}
          onClick={() => void submit(false)}
        >
          {tr('Review schedule')}
        </button>
        {error && <p role="alert">{tr(error)}</p>}
      </section>
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <Timer size={17} /> {tr('Node A · Protected windows')}
          </h2>
          <small>{tr('SUMO · SIMULATION')} {result && '· ' + clock(result.as_of)}</small>
        </div>
        {busy && <p role="status">{tr('Verifying the local exercise…')}</p>}
        {!result && (
          <p>
            {tr('Review the order and conflicts before running SUMO. Changes require a fresh review. These requests are independent of individual dispatch missions.')}
          </p>
        )}
        {result && (
          <>
            <div className="dc-line">
              <strong className={observed ? 'dc-ok' : 'dc-warn'}>
                {expired ? tr('Review expired') : tr(words(result.status))}
              </strong>
              <span>{tr('Wait limit ·')} {result.max_wait_s} s</span>
            </div>
            {!result.slots.length ? (
              <p className="dc-warn">
                {result.status === 'RELEASED'
                  ? tr('No active requests.')
                  : tr('No order meets the wait and expiry limits. Review the requests before starting.')}
              </p>
            ) : (
              <>
                <p>
                  {tr('One vehicle per protected window. Tier order applies within the wait and expiry limits. A change of approach adds 4 s yellow and 3 s all-red.')}
                </p>
                {result.reason === 'DEADLINE_REORDER' && (
                  <p className="dc-warn">{tr('Serving strictly by tier would miss a deadline. Review the revised order.')}</p>
                )}
                <div className="arb-timeline">
                  <div className="dc-line">
                    {[0, 1, 2, 3, 4].map((n) => (
                      <small key={n}>{(n * horizon) / 4} s</small>
                    ))}
                  </div>
                  {result.slots.map((slot, i) => {
                    const trip = observed?.trips.find((t) => t.vehicle === slot.vehicle);
                    const size = slot.dimensions_m;
                    return (
                      <div key={slot.vehicle} className="arb-slot">
                        <div className="dc-line">
                          <b>
                            {i + 1} · {slot.vehicle}
                          </b>
                          <span>
                            {slot.start_s}–{slot.end_s} s{' '}
                            {trip && tr(' · Delay ') + trip.delay_s.toFixed(2) + ' s'}
                          </span>
                        </div>
                        <div className="arb-track">
                          <span
                            style={{
                              marginLeft: (100 * slot.start_s) / horizon + '%',
                              width: (100 * (slot.end_s - slot.start_s)) / horizon + '%',
                            }}
                          />
                        </div>
                        <div className="dc-line">
                          <small>{slot.segments.join(' → ')}</small>
                          <small>
                            {size.length} × {size.width} × {size.height} m
                          </small>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
            {result.conflicts.length > 0 && (
              <div className="dc-review">
                <b>{tr('Conflicting requests')}</b>
                {result.conflicts.map((c) => (
                  <div className="dc-line" key={c.vehicles.join()}>
                    <span>{c.vehicles.join(' / ')}</span>
                    <span className="dc-warn">{tr(words(c.reason))}</span>
                  </div>
                ))}
              </div>
            )}
            {result.proposal_id && !expired && (
              <button className="dc-go" disabled={busy} onClick={() => void submit(true)}>
                {tr('Approve and run SUMO')}
              </button>
            )}
            {observed && (
              <>
                <div className="dc-window-values">
                  <div>
                    <small>{tr('Maximum delay')}</small>
                    <b>{observed.max_delay_s.toFixed(2)} s</b>
                  </div>
                  <div>
                    <small>{tr('Delay gap')}</small>
                    <b>{observed.delay_gap_s.toFixed(2)} s</b>
                  </div>
                  <div>
                    <small>{tr('Collisions / overlaps')}</small>
                    <b>
                      {observed.collisions} / {observed.overlaps}
                    </b>
                  </div>
                </div>
                <p>
                  <ShieldCheck size={15} /> {observed.verified_tls_steps} {tr('verified signal steps. Delay includes staging and SUMO time loss. Gap compares the longest and shortest delays.')}
                </p>
              </>
            )}
          </>
        )}
      </section>
    </div>
  );
}
