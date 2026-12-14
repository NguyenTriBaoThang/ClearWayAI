import { useTranslation } from '@/i18n/Language';
import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';
import { DownstreamStorage } from './DownstreamStorage';
import { CorridorReadiness } from './CorridorReadiness';
import { zones, type Zone, type Advisory } from './networkFeed';
import { useNetworkAdvisories } from './useNetworkAdvisories';
import './corridorGraph.css';

type Point = [number, number];
type Feature = {
  geometry: { type: 'Point'; coordinates: Point } | { type: 'LineString'; coordinates: Point[] };
  properties: {
    layer: string; edge_id?: string; node_id?: string; name?: string; roles?: string[];
    signalized?: boolean; camera_coverage?: string; state?: string; storage_estimate_vehicles?: number;
    exit_status?: string;
  };
};
type Corridor = {
  features: Feature[]; source: string; timestamp: number; mode: string; attribution: string;
  manual_review: { node_id: string; reason: string }[];
};

const routes = [
  { title: 'Bến Thành → Lý Thường Kiệt', dest_lat: 10.762622, dest_lon: 106.660172 },
  { title: 'Bến Thành → Chợ Rẫy', dest_lat: 10.757766, dest_lon: 106.659632 },
];
const styles = [
  { role: 'alternative', label: 'Alternative', color: '#9c91cc', width: 2, dash: '3 5' },
  { role: 'exit', label: 'Downstream exit', color: '#edb86a', width: 4, dash: undefined },
  { role: 'feeder', label: 'Upstream feeder', color: '#73c897', width: 3, dash: '7 5' },
  { role: 'route', label: 'Main route', color: '#66dcff', width: 3, dash: undefined },
  { role: 'approach', label: 'Scene approach', color: '#f0a6f1', width: 8, dash: undefined },
  { role: 'egress', label: 'Scene exit', color: '#ffd768', width: 4, dash: '4 2' },
];

function NetworkMap({ data, events }: { data: Corridor; events: Advisory[] }) {
  const tr = useTranslation();
  const points = data.features.flatMap(f => f.geometry.type === 'Point' ? [f.geometry.coordinates] : f.geometry.coordinates);
  const west = Math.min(...points.map(p => p[0]));
  const north = Math.max(...points.map(p => p[1]));
  const lonScale = Math.cos(north * Math.PI / 180);
  const scale = Math.min(580 / Math.max(1e-8, (Math.max(...points.map(p => p[0])) - west) * lonScale),
    220 / Math.max(1e-8, north - Math.min(...points.map(p => p[1]))));
  const project = ([lon, lat]: Point) => [30 + (lon - west) * lonScale * scale, 25 + (north - lat) * scale];
  const scene = data.features.find(f => f.properties.layer === 'scene');
  return <>
    <svg viewBox="0 0 640 275" role="img" aria-label={tr('Directed corridor and pickup zone')}>
      {styles.map(s => <g key={s.role} fill="none" stroke={s.color} strokeWidth={s.width} strokeDasharray={s.dash}>
        {data.features.map(f => {
          if (f.geometry.type !== 'LineString') return null;
          const p = f.properties;
          const applies = ['approach', 'egress'].includes(s.role) ? p.layer === s.role : p.layer === 'edge' && p.roles?.includes(s.role);
          return applies && <polyline key={p.edge_id} points={f.geometry.coordinates.map(pt => project(pt).join(',')).join(' ')}>
            <title>{p.name || p.edge_id} · {tr(s.label)}</title>
          </polyline>;
        })}
      </g>)}
      {data.features.map(f => {
        if (f.properties.layer !== 'edge' || f.geometry.type !== 'LineString') return null;
        const id = f.properties.edge_id;
        const affected = events.some(e => e.from_edge === id || e.to_edge === id);
        if (!id) return null;
        const alternative = events.some(e => e.alternative_link?.edge_id === id || e.alternative_link?.edge_ids?.includes(id));
        const feeder = events.find(e => e.feeder_review?.feeder === id)?.feeder_review;
        if (!affected && !alternative && !feeder) return null;
        const tone = affected ? '#ff9359' : feeder ? (feeder.risk === 'LOW' ? '#f4cd54' : '#ff737d') : '#90e8b3';
        return <polyline key={id} data-advisory-edge={id} fill="none" stroke={tone}
          strokeWidth="5" strokeDasharray={affected ? undefined : '6 3'}
          points={f.geometry.coordinates.map(pt => project(pt).join(',')).join(' ')}>
          <title>{tr(f.properties.name)} · {affected ? tr('Priority advisory') : tr(feeder?.reason ?? 'Suggested alternative')}</title>
        </polyline>;
      })}
      {data.features.map((f, i) => {
        if (f.geometry.type !== 'Point') return null;
        const [x, y] = project(f.geometry.coordinates);
        const p = f.properties;
        const pickup = p.layer === 'scene';
        return <circle key={i} cx={x} cy={y} r={pickup ? 8 : 3} stroke={pickup ? '#fff' : '#8ca1b8'}
          fill={pickup ? '#ad54b9' : p.layer === 'crossing' ? '#ffcc66' : p.signalized ? '#a5bfd5' : '#131f32'}>
          <title>{p.name || p.node_id} · {pickup ? tr('Pickup') : tr(p.layer)}</title>
        </circle>;
      })}
    </svg>
    <div className="corridor-legend">{styles.map(s => <span key={s.role}><i style={{ background: s.color }} />{tr(s.label)}</span>)}</div>
    <p>{tr('Pickup ·')} {tr(scene?.properties.name)} {tr('· Exit')} {tr(scene?.properties.exit_status)}</p>
    <details><summary>{tr('Road segments and manual review')}</summary>
      <ul>{data.features.filter(f => f.properties.layer === 'edge').map(({ properties: p }) =>
        <li key={p.edge_id}>{p.edge_id} · {tr(p.name)} · {p.roles?.join(', ')} {tr('· traffic')} {tr(p.state)} · camera {tr(p.camera_coverage)} {tr('· estimated storage')} {p.storage_estimate_vehicles} {tr('vehicles')}</li>)}</ul>
      {data.manual_review.map(item => <div key={item.node_id + item.reason}>{item.node_id} · {tr(item.reason)}</div>)}
    </details>
    <small>{tr(data.mode)} · {tr(data.source)} · {new Date(data.timestamp * 1000).toISOString()} · {tr(data.attribution)}</small>
  </>;
}

export function CorridorGraphMap() {
  const tr = useTranslation();
  const [selected, select] = useState(0);
  const [buffer, setBuffer] = useState(250);
  const [data, setData] = useState<Corridor | null>(null);
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const [zone, setZone] = useState<Zone>('node_a');
  const { events, connected } = useNetworkAdvisories(zone);
  useEffect(() => {
    const controller = new AbortController();
    const { dest_lat, dest_lon } = routes[selected];
    setData(null);
    setError('');
    async function load() {
      const response = await fetch(`${API_BASE_URL}/api/v2/routing/corridor`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify({ origin_lat: 10.776889, origin_lon: 106.700806, dest_lat, dest_lon, buffer_m: buffer }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const corridor: Corridor = await response.json();
      if (!controller.signal.aborted) setData(corridor);
    }
    load().catch(err => { if (!controller.signal.aborted) setError(String(err)); });
    return () => controller.abort();
  }, [selected, buffer, attempt]);
  return <section className="corridor-graph">
    <div className="corridor-graph-controls">{routes.map((route, i) => <button className="corridor-route-button" key={route.title}
      aria-pressed={i === selected} onClick={() => select(i)}>{tr(route.title)}</button>)}
      <label>{tr('Scene buffer')} <select value={buffer} onChange={e => setBuffer(Number(e.target.value))}>
        {[100, 250, 500, 1500].map(n => <option key={n} value={n}>{n} m</option>)}
      </select></label>
    </div>
    {error ? <p role="alert">{tr('Corridor unavailable (')}{tr(error)}). <button onClick={() => retry(attempt + 1)}>{tr('Retry')}</button></p>
      : data ? <NetworkMap data={data} events={events} /> : <p role="status">{tr('Loading corridor…')}</p>}
    <label>{tr('Map app mock · VMS zone')} <select value={zone} onChange={e => setZone(e.target.value as Zone)}>
      {zones.map(z => <option key={z} value={z}>VMS-{z.slice(-1).toUpperCase()}</option>)}
    </select></label>
    <div aria-live="polite">{events.length ? events.map(e =>
      <p key={e.mission_id + e.from_edge}>{tr(e.message)} <small>{e.from_edge} → {e.to_edge} · {e.mission_id} · v{e.route_version}</small>
        {e.alternative_link && <> {tr('Cân nhắc đường')} {tr(e.alternative_link.name)}.</>}
        {e.feeder_review && <span style={{ display: 'block' }}>
          <strong style={{ color: e.feeder_review.risk === 'LOW' ? '#f4cd54' : '#ff737d' }}>
            {tr('Feeder ·')} {tr(e.feeder_review.risk)}
          </strong> {tr('· Queue ≤')} {tr(e.feeder_review.queue_upper ?? 'unknown')} {tr('· Spare')} {tr(e.feeder_review.receiving ?? 'unknown')}
          {' '}{tr('· Wait bound')} {e.feeder_review.wait_upper_s == null ? tr('unknown') : e.feeder_review.wait_upper_s + ' s'}
          <br /><strong style={{ color: e.alternative_link ? '#90e8b3' : '#ff9298' }}>
            {tr('Bypass ·')} {tr(e.feeder_review.reason.replace(/_/g, ' ').toLowerCase())}
          </strong> {tr('· Spare')} {tr(e.feeder_review.parallel_receiving ?? 'unknown')}
        </span>}
      </p>) : <p>{connected ? tr('No current advisory in this zone.') : tr('Advisory feed unavailable.')}</p>}</div>
    <DownstreamStorage />
    <CorridorReadiness />
  </section>;
}
