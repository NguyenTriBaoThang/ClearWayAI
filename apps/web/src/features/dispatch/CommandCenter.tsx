import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Radio, Send, ShieldCheck } from 'lucide-react';
import { SourceInspector } from '../dashboard/CameraSources';
import { HcmcTwin } from '../digital-twin/HcmcTwin';
import { requestJSON } from '../../services/api';
import { DispatchMap, pair } from './DispatchMap';
import { Indicators, MissionBoard } from './MissionBoard';
import { SceneSummary } from './SceneSummary';
import { MissionArbitration } from './MissionArbitration';
import { ClearanceWindow } from './ClearanceWindow';
import { coordinates, newest, type Catalog, type Mode, type Snapshot } from './protocol';
import { base, operatorKey, signed, useDispatchStream } from './transport';
import './command.css';

const fields = ['Origin', 'Scene', 'Hospital'];
const endpoints = ['n_benthanh', 'n_ltk_scene', 'n_choray'];
const modes: Mode[] = ['OBSERVE', 'REPLAY', 'SIMULATION'];
export function CommandCenter() {
  const [mode, select] = useState<Mode>('OBSERVE');
  const [config, setConfig] = useState<Catalog>();
  const [issue, fail] = useState('');
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 15000);
    let active = true;
    setConfig(undefined);
    fail('');
    requestJSON<Catalog>(base + '?mode=' + mode, undefined, ctrl.signal)
      .then((data) => {
        if (active) setConfig(data);
      })
      .catch((e) => {
        if (active) fail('Command center unavailable. ' + e.message);
      })
      .finally(() => clearTimeout(timer));
    return () => {
      active = false;
      ctrl.abort();
      clearTimeout(timer);
    };
  }, [mode, attempt]);
  const ready = config?.mode === mode ? config : undefined;
  return (
    <div className="dc">
      <header className="dc-top">
        <div>
          <small>ClearWay AI / HCMC</small>
          <h1>Dispatch command center</h1>
        </div>
        <div className="dc-modes">
          {modes.map((name) => (
            <button
              key={name}
              aria-pressed={mode === name}
              disabled={name === 'SIMULATION' && ready?.simulation_allowed === false}
              onClick={() => select(name)}
            >
              {name}
            </button>
          ))}
        </div>
      </header>
      <div className="dc-line">
        <p>
          <ShieldCheck size={14} />{' '}
          {mode === 'SIMULATION' ? 'Simulation only · Use demo coordinates only' : 'Read only'} · Public
          controls disabled
        </p>
        <Link to="/dashboard">
          Operations dashboard <ArrowUpRight size={13} />
        </Link>
      </div>
      {issue ? (
        <div role="alert">
          {issue} <button onClick={() => retry((n) => n + 1)}>Retry</button>
        </div>
      ) : !ready ? (
        <p role="status">Loading dispatch graph…</p>
      ) : !ready.nodes.length || !ready.vehicles.length ? (
        <p role="status">No demo junctions or vehicles are configured.</p>
      ) : mode === 'REPLAY' ? (
        <section className="dc-replay">
          <HcmcTwin />
        </section>
      ) : mode === 'OBSERVE' ? (
        <div className="dc-grid dc-observe">
          <div className="dc-stack">
            <DispatchMap config={ready} points={[]} snapshot={null} />
            <ClearanceWindow />
            <section className="dc-panel">
              <h2>Monitoring coverage</h2>
              <p>
                Camera samples have their own source and capture time. A replay cannot confirm current road
                conditions.
              </p>
              <p>
                {ready.simulation_allowed
                  ? 'Select SIMULATION to create or resume a demo mission.'
                  : 'Server policy restricts this session to read-only views.'}
              </p>
            </section>
          </div>
          <CameraPanel />
        </div>
      ) : (
        <Simulation config={ready} />
      )}
    </div>
  );
}

function CameraPanel({ replay = false }: { replay?: boolean }) {
  return (
    <section className="dc-panel">
      <h2>
        <Radio size={16} /> {replay ? 'Camera · Independent replay' : 'Camera observation'}
      </h2>
      <p>Turn off both overlays to inspect the approved source frame.</p>
      <SourceInspector readOnly replayOnly={replay} />
      {replay && (
        <Link to="/experiments" target="_blank" rel="noreferrer">
          Compare this replay in SUMO <ArrowUpRight size={14} />
        </Link>
      )}
    </section>
  );
}

function Simulation({ config }: { config: Catalog }) {
  const [batch, setBatch] = useState(false);
  const [points, setPoints] = useState(() =>
    endpoints.map((id) => {
      const node = config.nodes.find((n) => n.id === id);
      return node ? pair(node) : '';
    }),
  );
  const [field, focus] = useState(0);
  const [hospital, include] = useState(true);
  const [vehicle, choose] = useState(config.vehicles[0]);
  const [data, setData] = useState<Snapshot | null>(null);
  const [key, authorize] = useState<CryptoKey | null>(null);
  const secret = useRef<HTMLInputElement>(null);
  const [busy, wait] = useState(false);
  const [error, fail] = useState('');
  const [reason, explain] = useState('');
  const [resumeId, restore] = useState('');
  const [cancel, confirmCancel] = useState(false);
  const [fix, setFix] = useState(config.nodes[0].id);
  const [destination, setDestination] = useState('');
  const [condition, setCondition] = useState('normal');
  const [checkedRevision, setCheckedRevision] = useState<number | null>(null);
  const link = data?.plan.link_recovery.remaining_edges[0];
  const review = data?.route_review;
  const blocked = review && ['NO_FEASIBLE_ROUTE', 'ROUTE_BLOCKED', 'OFF_ROUTE'].includes(review.reason);
  const pending = useRef({ payload: '', token: '' });
  const accept = useCallback((value: Snapshot) => setData((current) => newest(current, value)), []);
  const m = data?.mission;
  const stream = useDispatchStream(m?.mission_id, key, config.instance_id, accept);
  const stale = stream.status !== 'Live';
  const terminal = m?.status === 'CLOSED' || m?.status === 'CANCELLED';
  const pendingApproval =
    review?.pending && m?.audit_trail[m.audit_trail.length - 1]?.event_type === 'AWAITING_OPERATOR_CONFIRMATION';
  const leg = m?.status === 'PLANNED' || m?.status === 'PASSING';
  const zone = data?.plan.scene_zone;
  const atScene = m?.status === 'ON_SCENE';
  const canChange = m?.hospital && (atScene || (leg && m.current_leg === 'SCENE_TO_HOSPITAL'));
  const disabled = busy || stale || data?.plan.status === 'MISSION_EXPIRED';
  const current = m
    ? [m.origin, m.scene, ...(m.hospital ? [m.hospital] : [])].map(pair)
    : points.slice(0, hospital ? 3 : 2);
  const setPoint = (i: number, value: string) =>
    setPoints((old) => old.map((item, n) => (i === n ? value : item)));
  async function run(action: string) {
    if (busy || !config.operator_configured) return;
    wait(true);
    fail('');
    try {
      const signing = key ?? (await operatorKey(secret.current?.value ?? ''));
      let suffix = '',
        body: object | undefined,
        token = '';
      if (action === 'create') {
        body = {
          origin: coordinates(points[0]),
          scene: coordinates(points[1]),
          hospital: hospital ? coordinates(points[2]) : null,
          vehicle_id: vehicle,
        };
        const payload = JSON.stringify(body);
        if (pending.current.payload !== payload) pending.current = { payload, token: crypto.randomUUID() };
        token = pending.current.token;
      } else if (action === 'resume') {
        if (!/^disp-[a-f0-9]{8}$/.test(resumeId.trim())) throw Error('Enter the demo mission ID.');
        suffix = '/' + resumeId.trim();
      } else if (data) {
        suffix = '/' + data.mission.mission_id + '/' + action;
        const traffic = link && condition !== 'normal' ? {
          [link]: {
            observed_at: data.as_of,
            ...(condition === 'closed' ? { closed: true } : { simulated_kmh: 5, storage_free: 0.1 }),
          },
        } : {};
        body = {
          revision: data.revision,
          route_version: data.plan.route_version,
          route_id: data.plan.route_id,
          ...(action === 'check' ? { node_id: fix, traffic } : {}),
          ...(action === 'locate' ? { node_id: fix } : {}),
          ...(action === 'destination' ? { node_id: destination } : {}),
          ...(action === 'cancel' ? { reason } : {}),
        };
      } else return;
      const result = await signed(signing, config.instance_id, suffix, body, token);
      if (secret.current) secret.current.value = '';
      authorize(signing);
      accept(result);
      if (action !== 'locate') setDestination('');
      setCheckedRevision(action === 'check' ? result.revision : null);
      if (action !== 'check') setCondition('normal');
      confirmCancel(false);
      explain('');
      setFix(
        config.nodes.find((n) => pair(n) === pair(result.mission.current_gps ?? result.mission.origin))?.id ??
          config.nodes[0].id,
      );
    } catch (e) {
      fail(e instanceof Error ? e.message : String(e));
    } finally {
      wait(false);
    }
  }
  const primary = (action: string, label: string) => (
    <button
      className="dc-go"
      disabled={
        busy ||
        stale ||
        data?.plan.status === 'MISSION_EXPIRED' ||
        (action === 'pickup' && (m?.hospital_unavailable || zone?.fix !== 'STOPPED' || !zone.egress.length)) ||
        (leg && action !== 'approve' && (Boolean(blocked) || data?.plan.status !== 'TRACKING'))
      }
      onClick={() => void run(action)}
    >
      {label}
    </button>
  );
  const views = (
    <div className="dc-line">
      <div className="dc-modes">
        <button disabled={busy} aria-pressed={!batch} onClick={() => setBatch(false)}>Single mission</button>
        <button disabled={busy} aria-pressed={batch} onClick={() => setBatch(true)}>Multi-vehicle arbitration</button>
      </div>
    </div>
  );
  if (batch) return <>{views}<MissionArbitration config={config} /></>;
  return (
    <>
      {!m && views}
      <div className="dc-grid">
        <section className="dc-panel dc-form">
          <div className="dc-line">
            <h2>{m ? m.vehicle_id : 'New mission'}</h2>
            <small className={stale ? 'dc-warn' : 'dc-ok'}>
              {m ? 'WS · ' + stream.status + (stream.sequence ? ' #' + stream.sequence : '') : 'Demo fleet'}
            </small>
          </div>
          {!m ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run('create');
              }}
            >
              <label>
                Demo vehicle
                <select value={vehicle} onChange={(e) => choose(e.target.value)}>
                  {config.vehicles.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <p>Focus a field and select a junction on the map, or enter latitude, longitude.</p>
              {fields.map((name, i) => (
                <div key={name}>
                  {i === 2 && (
                    <label className="dc-check">
                      <input
                        type="checkbox"
                        checked={hospital}
                        onChange={(e) => {
                          include(e.target.checked);
                          focus(e.target.checked ? 2 : 0);
                        }}
                      />
                      Transport to hospital
                    </label>
                  )}
                  {(i !== 2 || hospital) && (
                    <label className={field === i ? 'dc-key' : ''}>
                      {name}
                      <input
                        required
                        value={points[i]}
                        onFocus={() => focus(i)}
                        onChange={(e) => setPoint(i, e.target.value)}
                      />
                    </label>
                  )}
                </div>
              ))}
              {!config.operator_configured && (
                <p className="dc-warn">
                  Operator signing is not configured. Set CLEARWAY_DEMO_OPERATOR_KEY on the API host before
                  starting the server. See the Dispatch section in README.
                </p>
              )}
              <label>
                Demo operator key
                <input
                  ref={secret}
                  required
                  type="password"
                  autoComplete="off"
                  placeholder="Session only · HMAC"
                />
              </label>
              <button className="dc-go" disabled={busy || !config.operator_configured}>
                <Send size={14} /> Dispatch mission
              </button>
              <details>
                <summary>Resume by mission ID</summary>
                <input
                  aria-label="Mission ID"
                  placeholder="disp-…"
                  value={resumeId}
                  onChange={(e) => restore(e.target.value)}
                />
                <button
                  type="button"
                  disabled={busy || !config.operator_configured}
                  onClick={() => void run('resume')}
                >
                  Resume mission
                </button>
              </details>
            </form>
          ) : (
            <>
              <b>{m.mission_id}</b>
              <p>Save the ID to resume after leaving this screen.</p>
              {current.map((point, i) => (
                <div key={i} className="dc-line">
                  <span>{fields[i]}</span>
                  <small>{point}</small>
                </div>
              ))}
              <p>
                {m.status} · {m.current_leg}
              </p>
              {stale && (
                <div role="status">
                  Waiting for a fresh snapshot. <button onClick={stream.reconnect}>Reconnect</button>
                </div>
              )}
              {m.status === 'PLANNED' && primary('depart', 'Start simulated leg')}
              {m.status === 'PASSING' &&
                primary(
                  'arrive',
                  m.current_leg === 'DISPATCH_TO_SCENE'
                    ? 'Simulate scene arrival'
                    : 'Simulate hospital arrival',
                )}
              {m.status === 'ON_SCENE' &&
                (m.hospital ? primary('pickup', 'Confirm pickup') : primary('recover', 'Start recovery'))}
              {m.status === 'RECOVERY' && primary('close', 'Close mission')}
              {canChange && zone && (
                <div className="dc-review">
                  <b>Receiving hospital · simulation</b>
                  {atScene && !zone.egress.length && <p className="dc-warn">No usable scene exit. Transport is on hold.</p>}
                  <span className={m.hospital_unavailable ? 'dc-warn' : 'dc-ok'}>
                    {config.nodes.find((n) => n.id === zone.hospital_node)?.label}
                    {m.hospital_unavailable && ' · Unavailable. Select a replacement.'}
                  </span>
                  {!m.hospital_unavailable && (
                    <button disabled={disabled} onClick={() => void run('unavailable')}>
                      Simulate hospital unavailable
                    </button>
                  )}
                  <label>
                    Mock hospital location
                    <select value={destination} onChange={(e) => setDestination(e.target.value)}>
                      <option value="">Select a junction</option>
                      {config.nodes.filter((n) => n.id !== zone.node_id && n.id !== zone.hospital_node &&
                        !zone.unavailable_nodes.includes(n.id) && n.id !== 'n_alley_mid').map((n) => (
                        <option key={n.id} value={n.id}>{n.label}</option>
                      ))}
                    </select>
                  </label>
                  <button disabled={disabled || !destination} onClick={() => void run('destination')}>
                    Confirm destination
                  </button>
                </div>
              )}
              {((atScene && zone?.fix !== 'STOPPED') || (leg && m.hospital_unavailable)) && (
                <div className="dc-review">
                  {atScene && <p className="dc-warn">Confirm a stationary position inside the scene zone to continue.</p>}
                  <label>
                    Simulated stop
                    <select value={fix} onChange={(e) => setFix(e.target.value)}>
                      {config.nodes.map((n) => <option key={n.id} value={n.id}>{n.label}</option>)}
                    </select>
                  </label>
                  <button disabled={disabled} onClick={() => void run('locate')}>Refresh stop position</button>
                </div>
              )}
              {leg && !m.hospital_unavailable && data.plan.status !== 'TRACKING' && (
                <p className="dc-warn">
                  {data.plan.status}. Review the position and route before continuing.
                </p>
              )}
              {leg && !m.hospital_unavailable && (
                <details className="dc-reroute" open={Boolean(review)}>
                  <summary>Review reroute</summary>
                  <label>
                    Simulated GPS fix
                    <select value={fix} onChange={(e) => setFix(e.target.value)}>
                      {config.nodes.map((n) => (
                        <option key={n.id} value={n.id}>
                          {n.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Simulated traffic {link && '· ' + link}
                    <select value={condition} disabled={!link} onChange={(e) => {
                      setCondition(e.target.value);
                      setCheckedRevision(null);
                    }}>
                      <option value="normal">Free flow</option>
                      <option value="slow">Heavy traffic · 5 km/h</option>
                      <option value="closed">Road closed</option>
                    </select>
                  </label>
                  <p>Check twice within 15 seconds for a detour. Closures trigger immediate review.</p>
                  <button disabled={busy || stale} onClick={() => void run('check')}>
                    Check position
                  </button>
                  {review && (
                    <div aria-live="polite" className="dc-review">
                      <p>Last check · {review.reason.replace(/_/g, ' ').toLowerCase()}</p>
                      {(['current', 'proposed'] as const).map((key) => {
                        const route = review[key];
                        if (!route || (key === 'proposed' && review.reason === 'KEEP_ROUTE')) return null;
                        return <p key={key} className={key}>
                          <strong>{key === 'current' ? 'Current' : 'Proposed'} ETA · {Math.round(route.eta_s)} s</strong>
                          {' '}({Math.floor(route.lower_s)}–{Math.ceil(route.upper_s)} s)
                          <br />{route.edge_ids.join(' → ')}
                        </p>;
                      })}
                      {!review.proposed && <p className="dc-warn">No accessible route. Review the simulated conditions.</p>}
                    </div>
                  )}
                  {pendingApproval && (
                    <>
                      {review.start !== fix || checkedRevision !== data.revision || data.as_of - review.as_of >= 15 ?
                        <p className="dc-warn">Check position again before approval.</p> :
                        primary('approve', 'Approve reroute')}
                    </>
                  )}
                </details>
              )}
              {!terminal && !cancel && (
                <button className="dc-stop" disabled={busy} onClick={() => confirmCancel(true)}>
                  Cancel mission
                </button>
              )}
              {cancel && !terminal && (
                <>
                  <label>
                    Cancellation reason (no personal details)
                    <input maxLength={180} value={reason} onChange={(e) => explain(e.target.value)} />
                  </label>
                  <div className="dc-line">
                    <button disabled={busy} onClick={() => confirmCancel(false)}>
                      Keep mission
                    </button>
                    <button
                      className="dc-stop"
                      disabled={busy || !reason.trim()}
                      onClick={() => void run('cancel')}
                    >
                      Confirm cancellation
                    </button>
                  </div>
                </>
              )}
              {(terminal || stream.status === 'Denied' || data.plan.status === 'MISSION_EXPIRED') && (
                <button
                  onClick={() => {
                    setData(null);
                    authorize(null);
                    pending.current = { token: '', payload: '' };
                    restore('');
                    fail('');
                  }}
                >
                  New session
                </button>
              )}
            </>
          )}
          {busy && <p role="status">Waiting for API…</p>}
          {error && <p role="alert">{error}</p>}
        </section>
        <div className="dc-stack">
          <DispatchMap
            config={config}
            snapshot={data}
            points={current}
            pick={
              m
                ? undefined
                : (n) => {
                    setPoint(field, pair(n));
                    focus((field + 1) % (hospital ? 3 : 2));
                  }
            }
          />
          <Indicators data={data} stale={!!m && stale} />
          {data && <SceneSummary data={data} stale={stale} />}
        </div>
      </div>
      <div className="dc-grid">
        <CameraPanel replay />
        <div className="dc-stack">
          {data ? (
            <MissionBoard data={data} stale={stale} />
          ) : (
            <section className="dc-panel">
              <h2>Mission timeline</h2>
              <p>
                No mission selected. Dispatch or resume a simulation to see leg progress, route decisions and
                the operator event log.
              </p>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
