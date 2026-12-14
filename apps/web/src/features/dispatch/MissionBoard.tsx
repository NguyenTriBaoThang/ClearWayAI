import { useTranslation } from '@/i18n/Language';
import { Activity, History, Route } from 'lucide-react';
import { clock, eta, phase, seconds, words, type Snapshot } from './protocol';

export function Indicators({ data, stale }: { data: Snapshot | null; stale: boolean }) {
  const tr = useTranslation();
  const plan = stale ? undefined : data?.plan;
  const rows = plan?.route_edges.map((id) => plan.edges.find((e) => e.edge_id === id));
  const first = rows?.find((e) => e && e.state !== 'RELEASE');
  const final = rows?.[rows.length - 1];
  const value = stale ? 'Stale' : 'Unknown';
  const fields = [
    ['Leg ETA', stale ? value : eta(final), final?.eta_basis ?? 'Arrival window'],
    [
      'Clearance bound',
      stale ? value : seconds(first?.clearance?.upper_s),
      first?.clearance?.model ?? 'Next junction',
    ],
    ['Inflow gate', plan?.inflow_gate.action ?? value, plan?.inflow_gate.reason ?? 'Awaiting plan'],
    ['Readiness', plan?.readiness.state ?? value, plan?.readiness.reason ?? plan?.status ?? 'Awaiting evidence'],
  ];
  return (
    <div className="dc-stats">
      {fields.map(([label, num, source]) => (
        <div key={label}>
          <small>{tr(label)}</small>
          <b>{tr(num)}</b>
          <small>{tr(words(source))}</small>
        </div>
      ))}
    </div>
  );
}

export function MissionBoard({ data, stale }: { data: Snapshot; stale: boolean }) {
  const tr = useTranslation();
  const { mission: m, plan: p } = data;
  const stages = [
    'Dispatched',
    'To scene',
    'On scene',
    ...(m.hospital ? ['To hospital'] : []),
    'Recovery',
    'Closed',
  ];
  const active = phase(m);
  return (
    <>
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <Route size={17} /> {tr('Mission timeline')}
          </h2>
          <strong>{tr(active)}</strong>
        </div>
        <ol className="dc-stages">
          {stages.map((s, i) => (
            <li
              key={s}
              aria-current={s === active ? 'step' : undefined}
              className={i < stages.indexOf(active) ? 'done' : ''}
            >
              {tr(s)}
            </li>
          ))}
        </ol>
        <p>
          {tr(m.source)} · {tr(data.mode)} · {clock(data.as_of)} · {tr(m.current_gps?.source ?? 'GPS unknown')}{' '}
          {m.current_gps && clock(m.current_gps.timestamp)}
          {m.current_gps && data.as_of - m.current_gps.timestamp >= 15 && (
            <b className="dc-warn"> {tr('· Stale GPS')}</b>
          )}
        </p>
        <p>
          {tr('Route v')}{p.route_version} · {p.route_id} ·{' '}
          {!data.lock_until
            ? tr('Released')
            : data.lock_until <= data.as_of
              ? tr('Lock expired')
              : tr('Soft lock until ') + clock(data.lock_until)}
        </p>
      </section>
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <Activity size={17} /> {tr('Gate and drain plan')}
          </h2>
          <small>
            {tr(data.source)} · {clock(data.as_of)}
          </small>
        </div>
        {stale ? (
          <p role="alert">{tr('Stream stale. Last snapshot retained. Waiting for resync.')}</p>
        ) : (
          <>
            <p>
              {tr('Gate ·')} {tr(words(p.inflow_gate.action))} · {tr(words(p.inflow_gate.reason))}
            </p>
            <div className="dc-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{tr('Link')}</th>
                    <th>ETA</th>
                    <th>{tr('Clearance')}</th>
                    <th>{tr('Drain')}</th>
                    <th>{tr('Decision and reason')}</th>
                  </tr>
                </thead>
                <tbody>
                  {p.route_edges.map((id) => {
                    const e = p.edges.find((item) => item.edge_id === id);
                    const r = p.readiness.segments.find((item) => item.edge_id === id);
                    return (
                      <tr key={id}>
                        <td>
                          {id}
                          <small>{tr(r?.state ?? 'Unknown')}</small>
                        </td>
                        <td>{tr(eta(e))}</td>
                        <td>
                          {tr(seconds(e?.clearance?.upper_s))}
                          <small>{tr(e?.clearance?.reason)}</small>
                        </td>
                        <td>
                          {tr(e?.downstream?.action ?? 'Unknown')}
                          <small>{tr(e?.downstream?.reason)}</small>
                        </td>
                        <td>
                          {tr(e?.state ?? 'Unknown')}
                          <small>
                            {tr(e?.reason)} · {tr(r?.reason ?? 'No current evidence')}
                          </small>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p>
              {tr('Recovery ·')} {tr(words(p.link_recovery.reason))} {tr('· Passed links')}{' '}
              {p.link_recovery.passed_edges.join(', ') || tr('none confirmed')}
            </p>
          </>
        )}
      </section>
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <History size={17} /> {tr('Event log')}
          </h2>
          <small>{tr('Revision')} {data.revision} {tr('· newest first')}</small>
        </div>
        <ol className="dc-events">
          {[...m.audit_trail].reverse().map((e, i) => (
            <li key={data.revision - i}>
              <time>{clock(e.timestamp)}</time>
              <div>
                <b>{tr(e.to_status)}</b> · {e.actor}
                <p>{tr(e.reason || e.event_type)}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
