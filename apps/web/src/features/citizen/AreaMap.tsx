import { useTranslation } from '@/i18n/Language';
import { zones, type Advisory, type Zone } from '../corridor/networkFeed';

// Deliberately schematic. These are SVG positions, never mission or GPS locations.
const roads: Record<string, [string, string]> = {
  e_ntmk_1: ['Nguyễn Thị Minh Khai', 'M568 218 L490 140'],
  e_3t2_1: ['3 Tháng 2 · I', 'M490 140 H305'],
  e_3t2_2: ['3 Tháng 2 · II', 'M305 140 H132'],
  e_ltk_1: ['Lý Thường Kiệt · I', 'M132 140 L67 205 V248'],
  e_ltk_2: ['Lý Thường Kiệt · II', 'M67 248 V307 H127'],
  e_thd_1: ['Trần Hưng Đạo', 'M568 218 V307 H475'],
  e_hv_1: ['Hùng Vương · I', 'M475 307 H305'],
  e_hv_2: ['Hùng Vương · II', 'M305 307 H127'],
  e_conn_caothang_hv: ['Nguyễn Tri Phương', 'M305 140 V307'],
  e_alley_1: ['Hẻm 284', 'M132 140 V227'],
  e_alley_2: ['Hẻm 284', 'M132 227 L127 307'],
};
const hubs = [[490, 140], [305, 140], [132, 140], [67, 248]];
const edge = (id: string) => id.replace(/_rev$/, '');
export const roadName = (id: string) => roads[edge(id)]?.[0] ?? id;

export function AreaMap({ zone, events }: { zone: Zone; events: Advisory[] }) {
  const tr = useTranslation();
  const affected = new Set(events.flatMap(e => [edge(e.from_edge), edge(e.to_edge)]));
  const alternatives = new Set(events.flatMap(({ alternative_link: a }) =>
    a ? (a.edge_ids ?? [a.edge_id]).map(edge) : []));
  return <div className="ca-map">
    <svg viewBox="0 0 624 374" role="img" aria-label={tr('Area road diagram')}>
      <defs>
        <pattern id="ca-blocks" width="78" height="57" patternTransform="rotate(-15)" patternUnits="userSpaceOnUse">
          <rect x="3" y="3" width="72" height="51" rx="5" fill="#101f35" stroke="#213450"/>
          <path d="M30 4V54M31 30H75" stroke="#182b45" strokeWidth="4"/>
        </pattern>
      </defs>
      <rect width="624" height="374" fill="#192d48"/>
      <rect width="624" height="374" fill="url(#ca-blocks)"/>
      <path d="M-10 57 Q130 105 206 47 T433 51 T654 20" stroke="#134667" strokeWidth="19" fill="none"/>
      <g strokeLinecap="round" strokeLinejoin="round" fill="none">
        {Object.entries(roads).map(([id, [, path]]) => {
          const hit = affected.has(id);
          const alt = !hit && alternatives.has(id);
          const color = hit ? '#ffb755' : alt ? '#53edbd' : '#576e8c';
          return <g key={id} data-affected={hit ? id : undefined} data-bypass={alt ? id : undefined}>
            <path d={path} stroke="#061225" strokeWidth="17"/>
            <path d={path} stroke={color} strokeWidth={hit || alt ? 10 : 6}
              strokeDasharray={alt ? '11 9' : undefined}/>
          </g>;
        })}
      </g>
      <g textAnchor="middle" fontSize="17" fontWeight="600" fill="#d6e5fa" stroke="#0c192b"
        strokeWidth="5" paintOrder="stroke">
        <text x="215" y="116">3 Tháng 2</text>
        <text x="405" y="116">3 Tháng 2</text>
        <text x="541" y="139">NTMK</text>
        <text x="217" y="343">Hùng Vương</text>
        <text x="385" y="343">Hùng Vương</text>
        <text x="525" y="343">Trần Hưng Đạo</text>
        <text x="400" y="229">Nguyễn Tri Phương</text>
        <text x="109" y="83">Lý Thường Kiệt</text>
      </g>
      {hubs.map(([x,y], i) => {
        const selected = zones[i] === zone;
        return <g key={i} transform={'translate(' + x + ',' + y + ')'}>
          {selected && <circle r="33" fill="#48e3fa22" stroke="#58dff9" strokeDasharray="3 5"/>}
          <circle r="18" fill={selected ? '#61e4f8' : '#142941'} stroke="#9ad7ef" strokeWidth="2"/>
          <text textAnchor="middle" y="7" fontSize="20" fontWeight="800" fill={selected ? '#052537' : 'white'}>
            {'ABCD'[i]}
          </text>
        </g>;
      })}
    </svg>
    <div className="ca-legend">
      <span>{tr('Affected segments')}</span>
      <span>{tr('Suggested road')}</span>
      <small>{tr('Diagram only · Not for navigation')}</small>
    </div>
  </div>;
}
