import { Activity, History, Route } from 'lucide-react';
import { clock, eta, phase, seconds, words, type Snapshot } from './protocol';

export function Indicators({ data, stale }: { data: Snapshot | null; stale: boolean }) {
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
          <small>{label}</small>
          <b>{num}</b>
          <small>{words(source)}</small>
        </div>
      ))}
    </div>
  );
}

export function MissionBoard({ data, stale }: { data: Snapshot; stale: boolean }) {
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
            <Route size={17} /> Mission timeline
          </h2>
          <strong>{active}</strong>
        </div>
        <ol className="dc-stages">
          {stages.map((s, i) => (
            <li
              key={s}
              aria-current={s === active ? 'step' : undefined}
              className={i < stages.indexOf(active) ? 'done' : ''}
            >
              {s}
            </li>
          ))}
        </ol>
        <p>
          {m.source} · {data.mode} · {clock(data.as_of)} · {m.current_gps?.source ?? 'GPS unknown'}{' '}
          {m.current_gps && clock(m.current_gps.timestamp)}
          {m.current_gps && data.as_of - m.current_gps.timestamp >= 15 && (
            <b className="dc-warn"> · Stale GPS</b>
          )}
        </p>
        <p>
          Route v{p.route_version} · {p.route_id} ·{' '}
          {!data.lock_until
            ? 'Released'
            : data.lock_until <= data.as_of
              ? 'Lock expired'
              : 'Soft lock until ' + clock(data.lock_until)}
        </p>
      </section>
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <Activity size={17} /> Gate and drain plan
          </h2>
          <small>
            {data.source} · {clock(data.as_of)}
          </small>
        </div>
        {stale ? (
          <p role="alert">Stream stale. Last snapshot retained. Waiting for resync.</p>
        ) : (
          <>
            <p>
              Gate · {words(p.inflow_gate.action)} · {words(p.inflow_gate.reason)}
            </p>
            <div className="dc-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Link</th>
                    <th>ETA</th>
                    <th>Clearance</th>
                    <th>Drain</th>
                    <th>Decision and reason</th>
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
                          <small>{r?.state ?? 'Unknown'}</small>
                        </td>
                        <td>{eta(e)}</td>
                        <td>
                          {seconds(e?.clearance?.upper_s)}
                          <small>{e?.clearance?.reason}</small>
                        </td>
                        <td>
                          {e?.downstream?.action ?? 'Unknown'}
                          <small>{e?.downstream?.reason}</small>
                        </td>
                        <td>
                          {e?.state ?? 'Unknown'}
                          <small>
                            {e?.reason} · {r?.reason ?? 'No current evidence'}
                          </small>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p>
              Recovery · {words(p.link_recovery.reason)} · Passed links{' '}
              {p.link_recovery.passed_edges.join(', ') || 'none confirmed'}
            </p>
          </>
        )}
      </section>
      <section className="dc-panel">
        <div className="dc-line">
          <h2>
            <History size={17} /> Event log
          </h2>
          <small>Revision {data.revision} · newest first</small>
        </div>
        <ol className="dc-events">
          {[...m.audit_trail].reverse().map((e, i) => (
            <li key={data.revision - i}>
              <time>{clock(e.timestamp)}</time>
              <div>
                <b>{e.to_status}</b> · {e.actor}
                <p>{e.reason || e.event_type}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
