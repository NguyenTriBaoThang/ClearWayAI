import { useTranslation } from '@/i18n/Language';
import { MapPin } from 'lucide-react';
import { clock, type Catalog, type Junction, type Point, type Snapshot } from './protocol';

const names: Record<string, string> = {
  n_benthanh: 'Bến Thành',
  n_ltk_scene: 'Lý Thường Kiệt',
  n_choray: 'Chợ Rẫy',
  n_ntmk_cmt8: 'CMT8',
  n_3t2_caothang: 'Cao Thắng',
  n_3t2_ltk: '3 Tháng 2',
  n_thd_nguyen_cu_trinh: 'Trần Hưng Đạo',
  n_hungvuong_nguyentriphuong: 'Hùng Vương',
  n_alley_mid: 'Hẻm 284',
};
const color = ['#48e4fa', '#ffbc6a', '#62e8b3'];
export const pair = (p: Point) => p.lat + ', ' + p.lon;

export function DispatchMap({
  config,
  points,
  snapshot,
  pick,
}: {
  config: Catalog;
  points: string[];
  snapshot: Snapshot | null;
  pick?: (node: Junction) => void;
}) {
  const tr = useTranslation();
  const { nodes, edges } = config;
  const west = Math.min(...nodes.map((n) => n.lon)),
    north = Math.max(...nodes.map((n) => n.lat));
  const scale = Math.min(
    588 / (Math.max(...nodes.map((n) => n.lon)) - west),
    225 / (north - Math.min(...nodes.map((n) => n.lat))),
  );
  const project = (lon: number, lat: number) => [65 + (lon - west) * scale, 46 + (north - lat) * scale];
  const route = snapshot?.plan.status === 'TRACKING' ? snapshot.plan.route_edges : [];
  const gps = snapshot?.mission.current_gps;
  const selected = points.map((point) => point.split(',').map(Number));
  const roads = (ids: string[], active: boolean) =>
    ids.map((id) => (
      <polyline
        key={id}
        points={edges[id]?.map(([lon, lat]) => project(lon, lat).join(',')).join(' ')}
        stroke={active ? '#39dffb' : '#395577'}
        strokeWidth={active ? 5 : 3}
        strokeLinecap="round"
        fill="none"
      />
    ));
  return (
    <section className="dc-panel dc-geo">
      <div className="dc-line">
        <h2>
          <MapPin size={16} /> {tr('HCMC · Dispatch graph')}
        </h2>
        <small>{snapshot ? tr('Route v') + snapshot.plan.route_version : tr('WGS84 · Demo junctions')}</small>
      </div>
      <div className="dc-map">
        <svg viewBox="0 0 720 316" aria-label={tr('HCMC demo road network')}>
          {roads(Object.keys(edges), false)}
          {roads(route, true)}
          {nodes.map((n) => {
            const [x, y] = project(n.lon, n.lat);
            const index = selected.findIndex(([lat, lon]) => Math.hypot(n.lat - lat, n.lon - lon) < 0.00046);
            const tone = color[index] ?? '#a8c4e7';
            const labelY =
              n.id === 'n_ltk_scene'
                ? -21
                : n.id === 'n_alley_mid'
                  ? -26
                  : n.id === 'n_choray' || n.id === 'n_hungvuong_nguyentriphuong'
                    ? 31
                    : -19;
            return (
              <g
                key={n.id}
                data-id={n.id}
                transform={'translate(' + x + ' ' + y + ')'}
                role={pick ? 'button' : 'img'}
                aria-label={tr(n.label)}
                tabIndex={pick ? 0 : undefined}
                onClick={() => pick?.(n)}
                onKeyDown={(e) => {
                  if (pick && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    pick(n);
                  }
                }}
              >
                <title>
                  {tr(n.label)} · {pair(n)}
                </title>
                <circle r={index >= 0 ? 17 : 12} fill={tone} fillOpacity=".13" />
                <circle r={index >= 0 ? 10 : 6} fill="#0d2036" stroke={tone} strokeWidth="2" />
                {index >= 0 && (
                  <text fill={tone} y="4" fontSize="11">
                    {index === 0 && selected[2] && Math.hypot(n.lat - selected[2][0], n.lon - selected[2][1]) < 0.00046
                      ? 'A/H' : tr(['A', 'B', 'H'][index])}
                  </text>
                )}
                <text fill={tone} y={labelY} x={n.id === 'n_alley_mid' ? 54 : 0} className="dc-name">
                  {tr(names[n.id] ?? n.label)}
                </text>
              </g>
            );
          })}
          {gps && (
            <circle
              transform={'translate(' + project(gps.lon, gps.lat).join(' ') + ')'}
              r="15"
              stroke="white"
              fill="none"
              strokeDasharray="3 3"
              pointerEvents="none"
            />
          )}
        </svg>
      </div>
      <div className="dc-line">
        {points.length > 0 && <span className="dc-key">{tr('A · Origin')}</span>}
        {points.length > 1 && <span className="dc-warn">{tr('B · Scene')}</span>}
        {points.length > 2 && <span className="dc-ok">{tr('H · Hospital')}</span>}
        <small>
          {tr(config.source)} · {clock(config.as_of)}
        </small>
      </div>
      <small>{config.attribution}</small>
    </section>
  );
}
