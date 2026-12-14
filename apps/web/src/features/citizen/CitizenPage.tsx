import { useEffect, useRef, useState } from 'react';
import { ArrowRight, CircleAlert, Clock3, MapPin, Radio, Signpost, WifiOff } from 'lucide-react';
import { useTranslation } from '@/i18n/Language';
import { advisoryVersion, boardEvent, zones, type Zone } from '../corridor/networkFeed';
import { AreaMap, roadName } from './AreaMap';
import { profiles, type Profile } from './bridge';
import { SignPreview } from './SignPreview';
import { loadExample, useCitizenFeed, type Example } from './useCitizenFeed';
import './citizen.css';

const places = ['Cách Mạng Tháng 8', 'Cao Thắng', '3 Tháng 2', 'Lý Thường Kiệt'];

function Receiver({ zone, profile, example, revision }: {
  zone: Zone; profile: Profile; example: Example | null; revision: number;
}) {
  const tr = useTranslation();
  const feed = useCitizenFeed(zone, profile, example, revision);
  const event = boardEvent(feed.events, zone);
  const notices = event ? [event, ...feed.events.filter(item => item !== event)] : [];
  const offline = feed.failed || profile === 'offline';
  const status = offline ? 'Disconnected' : !feed.connected ? 'Waiting for packet'
    : feed.degraded ? 'Degraded link' : 'Receiving simulation';
  const label = 'VMS-' + zone.slice(-1).toUpperCase();
  return <>
    <div className="ca-grid">
      <section className="ca-panel">
        <div className="ca-row">
          <h2><MapPin size={17}/>{label} · {places[zones.indexOf(zone)]}</h2>
          <span role="status" className="ca-state" data-tone={offline ? 'off' : feed.degraded ? 'warn' : 'ok'}>
            {offline ? <WifiOff size={15}/> : <Radio size={15}/>}{tr(status)}
          </span>
        </div>
        <AreaMap events={feed.events} zone={zone}/>
      </section>
      <section className="ca-panel ca-receiver">
        <div className="ca-row"><h2><Signpost size={18}/>{tr('Simulated road sign')}</h2>
          {event && <b className="ca-version">{advisoryVersion(event)}</b>}
        </div>
        <SignPreview zone={zone} event={event} connected={feed.connected}/>
        <div className="ca-notices">
          {!event && <div className="ca-empty" role="status">
            {offline ? <WifiOff size={24}/> : <Radio size={24}/>}
            <strong>{tr(offline ? 'Feed unavailable' : feed.connected ? 'No current advisory' : 'Waiting for packet')}</strong>
            <p>{tr(offline ? 'Reconnect to receive a fresh snapshot.' : 'Only current notices in this area appear here.')}</p>
          </div>}
          {notices.map(item => {
            const link = item.alternative_link;
            const seconds = Math.ceil(item.expires_at - feed.now);
            return <article key={item.sequence} data-notice={item.sequence} data-severity={item.severity}>
              <div className="ca-row">
                <strong><CircleAlert size={16}/>{tr(item.severity === 'WARNING' ? 'Priority warning' : 'Priority notice')}</strong>
                <small>{advisoryVersion(item)}</small>
              </div>
              <p aria-live="polite">{tr(item.message)}</p>
              <div className="ca-segment">
                {roadName(item.from_edge)} <ArrowRight size={14}/> {roadName(item.to_edge)}
              </div>
              {link && <div className="ca-alt">
                {tr('Cân nhắc đường')} {(link.edge_ids ?? [link.edge_id]).map(roadName).join(' → ')}
                {' · '}{Math.ceil(link.expires_at - feed.now)} s
              </div>}
              <div className="ca-time"><Clock3 size={14}/> {tr('Notice valid for')}
                <b>{seconds} / {Math.ceil(item.expires_at - item.valid_from)} s</b>
              </div>
              <progress value={item.expires_at - feed.now} max={item.expires_at - item.valid_from}
                aria-label={tr('Remaining validity')}/>
            </article>;
          })}
        </div>
      </section>
    </div>
    <section className="ca-metrics" aria-label={tr('Mock packet counters')}>
      <div><small>{tr('Roadside unit → vehicle')}</small><b>RSU → OBU</b></div>
      <div><small>{tr('Last packet delay')}</small><b>{feed.delay == null ? '—' : feed.delay + ' ms'}</b></div>
      <div><small>{tr('Dropped packets')}</small><b data-stat="lost">{feed.dropped} / {feed.sent}</b></div>
      <div><small>{tr('Outdated packets ignored')}</small><b data-stat="ignored">{feed.ignored}</b></div>
      <div><small>{tr('Last snapshot · UTC')}</small><b>{feed.asOf && feed.connected
        ? new Date(feed.asOf * 1000).toISOString().slice(11,19) : '—'}</b></div>
    </section>
  </>;
}

export function CitizenPage() {
  const tr = useTranslation();
  const [zone, select] = useState<Zone>('node_b');
  const [profile, setProfile] = useState<Profile>('normal');
  const [example, setExample] = useState<Example | null>(null);
  const [revision, setRevision] = useState(1);
  const [loading, setLoading] = useState(false);
  const [failed, fail] = useState(false);
  const [expired, expire] = useState(false);
  const request = useRef<AbortController>();
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!example) return;
    const remaining = (example.seed.events[0].expires_at - example.seed.as_of) * 1000;
    const timer = window.setTimeout(() => expire(true), remaining - (performance.now() - example.start));
    return () => clearTimeout(timer);
  }, [example]);

  async function start() {
    const controller = new AbortController();
    request.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 5000);
    setLoading(true);
    fail(false);
    try {
      const next = await loadExample(controller.signal);
      select('node_b');
      setExample(next);
      expire(false);
      setRevision(1);
    } catch {
      fail(true);
    } finally {
      clearTimeout(timeout);
      setLoading(false);
    }
  }

  return <div className="ca-page">
    <div className="ca-heading">
      <div>
        <span className="ca-tag"><Radio size={15}/> V2X SIMULATED</span>
        <h1>{tr('Area advisories')}</h1>
        <p>{tr('Internal simulation only. No public broadcasts or hardware connection.')}</p>
      </div>
      <div className="ca-demo">
        {example && !expired && revision < 3 ? <>
          <button disabled={revision === 2} onClick={() => setRevision(2)}>{tr('Update notice')}</button>
          <button onClick={() => setRevision(3)}>{tr('Cancel notice')}</button>
        </> : <button className="ca-start" onClick={start} disabled={loading}>
          {tr(loading ? 'Loading…' : 'Start local demo')}
        </button>}
        {example && <button onClick={() => { setExample(null); fail(false); }}>{tr('Exit demo')}</button>}
      </div>
    </div>
    {failed && <p role="alert">{tr('Demo unavailable. Check the local API and try again.')}</p>}
    <div className="ca-toolbar">
      <div role="group" aria-label={tr('VMS zone')} className="ca-zones">
        {zones.map((id,i) => <button key={id} disabled={loading || !!example}
          aria-pressed={id === zone} onClick={() => select(id)}>VMS-{'ABCD'[i]}</button>)}
      </div>
      <label>{tr('Simulated link')}
        <select value={profile} onChange={e => setProfile(e.target.value as Profile)}>
          {Object.entries(profiles).map(([value, title]) =>
            <option key={value} value={value}>{tr(title)}</option>)}
        </select>
      </label>
      {profile !== 'normal' && <button onClick={() => setProfile('normal')}>{tr('Reconnect')}</button>}
    </div>
    <div className="ca-source">
      {example ? <>CITIZEN_DEMO · {tr(revision === 3 ? 'Cancellation sent' : expired
        ? 'Notice expired' : 'Private demo · VMS-B · 30 seconds')}</> : <>DISPATCH_VMS · {tr('Local dispatch feed')}</>}
    </div>
    <Receiver key={[zone, profile, example?.seed.instance].join('/')}
      zone={zone} profile={profile} example={example} revision={revision}/>
  </div>;
}
