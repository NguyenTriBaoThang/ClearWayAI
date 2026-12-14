import { useTranslation } from '@/i18n/Language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Radio, Send, ShieldCheck } from 'lucide-react';
import { SourceInspector } from '../dashboard/CameraSources';
import { HcmcTwin } from '../digital-twin/LazyHcmcTwin';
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
  const tr = useTranslation();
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
          <small>{tr('ClearWay AI / HCMC')}</small>
          <h1>{tr('Dispatch command center')}</h1>
        </div>
        <div className="dc-modes">
          {modes.map((name) => (
            <button
              key={name}
              aria-pressed={mode === name}
              disabled={name === 'SIMULATION' && ready?.simulation_allowed === false}
              onClick={() => select(name)}
            >
              {tr(name)}
            </button>
          ))}
        </div>
      </header>
      <div className="dc-line">
        <p>
          <ShieldCheck size={14} />{' '}
          {mode === 'SIMULATION' ? tr('Simulation only · Use demo coordinates only') : tr('Read only')} {tr('· Public controls disabled')}
        </p>
        <Link to="/dashboard">
          {tr('Operations dashboard')} <ArrowUpRight size={13} />
        </Link>
      </div>
      {issue ? (
        <div role="alert">
          {tr(issue)} <button onClick={() => retry((n) => n + 1)}>{tr('Retry')}</button>
        </div>
      ) : !ready ? (
        <p role="status">{tr('Loading dispatch graph…')}</p>
      ) : !ready.nodes.length || !ready.vehicles.length ? (
        <p role="status">{tr('No demo junctions or vehicles are configured.')}</p>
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
              <h2>{tr('Monitoring coverage')}</h2>
              <p>
                {tr('Camera samples have their own source and capture time. A replay cannot confirm current road conditions.')}
              </p>
              <p>
                {ready.simulation_allowed
                  ? tr('Select SIMULATION to create or resume a demo mission.')
                  : tr('Server policy restricts this session to read-only views.')}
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
  const tr = useTranslation();
  return (
    <section className="dc-panel">
      <h2>
        <Radio size={16} /> {replay ? tr('Camera · Independent replay') : tr('Camera observation')}
      </h2>
      <p>{tr('Turn off both overlays to inspect the approved source frame.')}</p>
      <SourceInspector readOnly replayOnly={replay} />
      {replay && (
        <Link to="/experiments" target="_blank" rel="noreferrer">
          {tr('Compare this replay in SUMO')} <ArrowUpRight size={14} />
        </Link>
      )}
    </section>
  );
}

function Simulation({ config }: { config: Catalog }) {
  const tr = useTranslation();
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
  const fault = data?.plan.watchdog?.fault;
  const needsFix = leg && !m?.current_gps && !m?.hospital_unavailable;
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
        needsFix ||
        (action === 'pickup' && (m?.hospital_unavailable || zone?.fix !== 'STOPPED' || !zone.egress.length)) ||
        (leg && action !== 'approve' && (Boolean(blocked) || data?.plan.status !== 'TRACKING'))
      }
      onClick={() => void run(action)}
    >
      {tr(label)}
    </button>
  );
  const views = (
    <div className="dc-line">
      <div className="dc-modes">
        <button disabled={busy} aria-pressed={!batch} onClick={() => setBatch(false)}>{tr('Single mission')}</button>
        <button disabled={busy} aria-pressed={batch} onClick={() => setBatch(true)}>{tr('Multi-vehicle arbitration')}</button>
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
            <h2>{m ? m.vehicle_id : tr('New mission')}</h2>
            <small className={stale ? 'dc-warn' : 'dc-ok'}>
              {m ? tr('WS · ') + tr(stream.status) + (stream.sequence ? ' #' + stream.sequence : '') : tr('Demo fleet')}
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
                {tr('Demo vehicle')}
                <select value={vehicle} onChange={(e) => choose(e.target.value)}>
                  {config.vehicles.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <p>{tr('Focus a field and select a junction on the map, or enter latitude, longitude.')}</p>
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
                      {tr('Transport to hospital')}
                    </label>
                  )}
                  {(i !== 2 || hospital) && (
                    <label className={field === i ? 'dc-key' : ''}>
                      {tr(name)}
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
                  {tr('Operator signing is not configured. Set CLEARWAY_DEMO_OPERATOR_KEY on the API host before starting the server. See the Dispatch section in README.')}
                </p>
              )}
              <label>
                {tr('Demo operator key')}
                <input
                  ref={secret}
                  required
                  type="password"
                  autoComplete="off"
                  placeholder={tr('Session only · HMAC')}
                />
              </label>
              <button className="dc-go" disabled={busy || !config.operator_configured}>
                <Send size={14} /> {tr('Dispatch mission')}
              </button>
              <details>
                <summary>{tr('Resume by mission ID')}</summary>
                <input
                  aria-label={tr('Mission ID')}
                  placeholder="disp-…"
                  value={resumeId}
                  onChange={(e) => restore(e.target.value)}
                />
                <button
                  type="button"
                  disabled={busy || !config.operator_configured}
                  onClick={() => void run('resume')}
                >
                  {tr('Resume mission')}
                </button>
              </details>
            </form>
          ) : (
            <>
              <b>{m.mission_id}</b>
              {data && !stale && !terminal && data.plan.route_edges.length > 0 &&
                <Link to={'/cameras#route=' + encodeURIComponent(data.plan.route_edges.join(','))}
                  target="_blank" rel="noreferrer">{tr('Cameras along this route')} ↗</Link>}
              <p>{tr('Save the ID to resume after leaving this screen.')}</p>
              {current.map((point, i) => (
                <div key={i} className="dc-line">
                  <span>{tr(fields[i])}</span>
                  <small>{point}</small>
                </div>
              ))}
              <p>
                {tr(m.status)} · {tr(m.current_leg)}
              </p>
              {stale && (
                <div role="status">
                  {tr('Waiting for a fresh snapshot.')} <button onClick={stream.reconnect}>{tr('Reconnect')}</button>
                </div>
              )}
              {fault && !terminal && (
                <p className="dc-warn" role="status">
                  {tr('Priority suspended')} · {tr(fault)}
                  {needsFix && <><br />{tr('Select the current junction and check position before continuing.')}</>}
                </p>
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
                  <b>{tr('Receiving hospital · simulation')}</b>
                  {atScene && !zone.egress.length && <p className="dc-warn">{tr('No usable scene exit. Transport is on hold.')}</p>}
                  <span className={m.hospital_unavailable ? 'dc-warn' : 'dc-ok'}>
                    {tr(config.nodes.find((n) => n.id === zone.hospital_node)?.label)}
                    {m.hospital_unavailable && tr(' · Unavailable. Select a replacement.')}
                  </span>
                  {!m.hospital_unavailable && (
                    <button disabled={disabled} onClick={() => void run('unavailable')}>
                      {tr('Simulate hospital unavailable')}
                    </button>
                  )}
                  <label>
                    {tr('Mock hospital location')}
                    <select value={destination} onChange={(e) => setDestination(e.target.value)}>
                      <option value="">{tr('Select a junction')}</option>
                      {config.nodes.filter((n) => n.id !== zone.node_id && n.id !== zone.hospital_node &&
                        !zone.unavailable_nodes.includes(n.id) && n.id !== 'n_alley_mid').map((n) => (
                        <option key={n.id} value={n.id}>{tr(n.label)}</option>
                      ))}
                    </select>
                  </label>
                  <button disabled={disabled || !destination} onClick={() => void run('destination')}>
                    {tr('Confirm destination')}
                  </button>
                </div>
              )}
              {((atScene && zone?.fix !== 'STOPPED') || (leg && m.hospital_unavailable)) && (
                <div className="dc-review">
                  {atScene && <p className="dc-warn">{tr('Confirm a stationary position inside the scene zone to continue.')}</p>}
                  <label>
                    {tr('Simulated stop')}
                    <select value={fix} onChange={(e) => setFix(e.target.value)}>
                      {config.nodes.map((n) => <option key={n.id} value={n.id}>{tr(n.label)}</option>)}
                    </select>
                  </label>
                  <button disabled={disabled} onClick={() => void run('locate')}>{tr('Refresh stop position')}</button>
                </div>
              )}
              {leg && !m.hospital_unavailable && data.plan.status !== 'TRACKING' && (
                <p className="dc-warn">
                  {tr(data.plan.status)}{tr('. Review the position and route before continuing.')}
                </p>
              )}
              {leg && !m.hospital_unavailable && (
                <details className="dc-reroute" open={Boolean(review) || needsFix}>
                  <summary>{tr('Review reroute')}</summary>
                  <label>
                    {tr('Simulated GPS fix')}
                    <select value={fix} onChange={(e) => setFix(e.target.value)}>
                      {config.nodes.map((n) => (
                        <option key={n.id} value={n.id}>
                          {tr(n.label)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {tr('Simulated traffic')} {link && '· ' + link}
                    <select value={condition} disabled={!link} onChange={(e) => {
                      setCondition(e.target.value);
                      setCheckedRevision(null);
                    }}>
                      <option value="normal">{tr('Free flow')}</option>
                      <option value="slow">{tr('Heavy traffic · 5 km/h')}</option>
                      <option value="closed">{tr('Road closed')}</option>
                    </select>
                  </label>
                  <p>{tr('Check twice within 15 seconds for a detour. Closures trigger immediate review.')}</p>
                  <button disabled={busy || stale} onClick={() => void run('check')}>
                    {tr('Check position')}
                  </button>
                  {review && (
                    <div aria-live="polite" className="dc-review">
                      <p>{tr('Last check ·')} {tr(review.reason.replace(/_/g, ' ').toLowerCase())}</p>
                      {(['current', 'proposed'] as const).map((key) => {
                        const route = review[key];
                        if (!route || (key === 'proposed' && review.reason === 'KEEP_ROUTE')) return null;
                        return <p key={key} className={key}>
                          <strong>{key === 'current' ? tr('Current') : tr('Proposed')} ETA · {Math.round(route.eta_s)} s</strong>
                          {' '}({Math.floor(route.lower_s)}–{Math.ceil(route.upper_s)} s)
                          <br />{route.edge_ids.join(' → ')}
                        </p>;
                      })}
                      {!review.proposed && <p className="dc-warn">{tr('No accessible route. Review the simulated conditions.')}</p>}
                    </div>
                  )}
                  {pendingApproval && (
                    <>
                      {review.start !== fix || checkedRevision !== data.revision || data.as_of - review.as_of >= 15 ?
                        <p className="dc-warn">{tr('Check position again before approval.')}</p> :
                        primary('approve', 'Approve reroute')}
                    </>
                  )}
                </details>
              )}
              {!terminal && !cancel && (
                <button className="dc-stop" disabled={busy} onClick={() => confirmCancel(true)}>
                  {tr('Cancel mission')}
                </button>
              )}
              {cancel && !terminal && (
                <>
                  <label>
                    {tr('Cancellation reason (no personal details)')}
                    <input maxLength={180} value={reason} onChange={(e) => explain(e.target.value)} />
                  </label>
                  <div className="dc-line">
                    <button disabled={busy} onClick={() => confirmCancel(false)}>
                      {tr('Keep mission')}
                    </button>
                    <button
                      className="dc-stop"
                      disabled={busy || !reason.trim()}
                      onClick={() => void run('cancel')}
                    >
                      {tr('Confirm cancellation')}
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
                  {tr('New session')}
                </button>
              )}
            </>
          )}
          {busy && <p role="status">{tr('Waiting for API…')}</p>}
          {error && <p role="alert">{tr(error)}</p>}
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
              <h2>{tr('Mission timeline')}</h2>
              <p>
                {tr('No mission selected. Dispatch or resume a simulation to see leg progress, route decisions and the operator event log.')}
              </p>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
