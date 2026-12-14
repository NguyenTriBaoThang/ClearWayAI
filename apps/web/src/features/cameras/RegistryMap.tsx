import {useTranslation} from '@/i18n/Language';
import type {Catalog} from '../dispatch/protocol';
import type {Entry} from './wall';

export function RegistryMap({catalog, cameras, edges, selected, choose}:{
  catalog?:Catalog; cameras:Entry[]; edges:string[]; selected:string; choose:(id:string)=>void;
}) {
  const tr = useTranslation();
  const registered = cameras.filter(c=>c.public?.lat != null && c.public.lon != null);
  const points = [...Object.values(catalog?.edges ?? {}).flat(), ...registered.map(c=>[c.public!.lon!,c.public!.lat!])];
  const x = points.map(p=>p[0]), y = points.map(p=>p[1]);
  const left = Math.min(...x), top = Math.max(...y);
  const w = Math.max(0.001,Math.max(...x)-left), h = Math.max(0.001,top-Math.min(...y));
  const scale = Math.min(326/w,152/h);
  const project = (lon:number,lat:number) => [190 + (lon-left-w/2)*scale,100 + (top-lat-h/2)*scale];
  return <>
    <div className="cw-map">
      <svg viewBox="0 0 380 200" role="img" aria-label={tr('Registered camera locations')}>
        {Object.entries(catalog?.edges ?? {}).map(([name,line])=><polyline key={name}
          points={line.map(([lon,lat])=>project(lon,lat).join(',')).join(' ')}
          stroke={edges.includes(name)?'#24dbfa':'#415f80'} strokeWidth={edges.includes(name)?4:2.5} fill="none" />)}
        {catalog?.nodes.map(n=>{
          const [cx,cy] = project(n.lon,n.lat);
          return <circle key={n.id} cx={cx} cy={cy} r="3" fill="#89a6bd"><title>{n.label}</title></circle>;
        })}
      </svg>
      {registered.map(c=>{
        const [x,y]=project(c.public!.lon!,c.public!.lat!);
        return <button key={c.id} title={tr(c.name)} aria-label={tr('Locate camera')+' '+c.id}
          style={{left:x/3.8+'%',top:y/2+'%'}} aria-pressed={selected===c.id}
          onClick={()=>choose(c.id)}>{cameras.indexOf(c)+1}</button>;
      })}
      <span>TP.HCM · WGS84</span>
    </div>
    <small>{registered.length} / {cameras.length} {tr('with map coordinates')} · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap</a></small>
  </>;
}
