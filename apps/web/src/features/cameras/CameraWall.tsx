import { useEffect, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Cctv, ExternalLink, MonitorOff, RefreshCw } from 'lucide-react';
import { useTranslation } from '@/i18n/Language';
import { API_BASE_URL } from '@/services/api';
import type { Catalog } from '../dispatch/protocol';
import { PreviewImage } from '../dashboard/CameraSources';
import { allowed, matches, type Entry, type Tile } from './wall';
import { endpoint, useWall } from './useWall';
import { RegistryMap } from './RegistryMap';
import { RoiEditor, type Draft, type Geometry } from './RoiEditor';
import grid from '../digital-twin/observationGrid.json';
import './wall.css';

const states: Record<string,string> = {
  REPLAY:'Replay', FRESH:'Fresh', STALE:'Stale frame', LOADING:'Loading', OFFLINE:'Offline',
  UNKNOWN:'Unknown', OCCLUDED:'View obstructed', UNAVAILABLE:'Unavailable',
  '403':'403 · Access denied', '429':'429 · Rate limited', LINK:'Source link only',
  METRIC:'Metric', PROXY_ONLY:'Image only', EB:'Eastbound', WB:'Westbound', NB:'Northbound', SB:'Southbound',
};
const percent = (v?:number|null)=>v==null?'—':(100*v).toFixed(1)+'%';
function fixture(c: Entry) {
  return c.source_type==='REPLAY' && c.id===grid.source && c.clip_sha256===grid.clip_sha256 && c.roi_version===grid.roi_version;
}
// The T101 bright-block series is independent of the active detector and never
// contributes to the control plane. Require an exact clip, frame and ROI match.
function measurements(c: Entry, tile: Tile | undefined, useGrid: boolean) {
  if (!useGrid || !tile || !fixture(c)) return tile;
  return {...tile,history:tile.history.map(row=>{
    const point = row.replayFrame!=null && row.version===grid.roi_version ? grid.frames[row.replayFrame] : undefined;
    return {...row, model:'T101 · fixture-bright-block', count:point?.count ?? null, occupancy:point?.occupancy ?? null};
  })};
}
function History({camera,tile}:{camera:Entry;tile?:Tile}) {
  const tr = useTranslation();
  const rows = tile?.history ?? [];
  const last = rows[rows.length-1];
  const max = Math.max(1,...rows.map(r=>r.count ?? 0));
  return <section className="cw-history">
    <h3>{tr('Recent observations')}</h3>
    <small>{camera.id} · {camera.source_type} · {last?.model ?? '—'} · ROI v{last?.version ?? camera.roi_version}</small>
    <div className="cw-key"><span>{tr(last?.model.startsWith('T101')?'Test blocks':'Count')} (0–{max})</span><span>{tr('Occupancy')} (0–100%)</span></div>
    <svg viewBox="0 0 420 86" role="img" aria-label={tr('Count and occupancy history')}>
      {rows.map((r,i)=>{
        const x = i*14+7;
        return <g key={i}>
          <title>{r.stamp} · {r.count ?? '—'} · {percent(r.occupancy)}</title>
          {r.count != null && <rect x={x-5} y={81-74*r.count/max} width={10} height={1+74*r.count/max} fill="#4fdcf6"/>}
          {r.occupancy != null && <circle cx={x} cy={81-74*r.occupancy} r="3" fill="#ffb558"/>}
        </g>;
      })}
    </svg>
    <div className="cw-key"><small>{rows[0]?.stamp ?? '—'}</small><small>{last?.stamp ?? '—'}</small></div>
    <details><summary>{tr('Sample values')} ({rows.length})</summary>
      <table><thead><tr><th>{tr('Time')}</th><th>{tr('Count')}</th><th>{tr('Occupancy')}</th></tr></thead>
      <tbody>{rows.map((r,i)=><tr key={i}><td>{r.stamp}</td><td>{r.count ?? '—'}</td><td>{percent(r.occupancy)}</td></tr>)}</tbody></table>
    </details>
  </section>;
}

export function CameraWall() {
  const tr = useTranslation();
  const {hash} = useLocation();
  const route = useMemo(()=>new URLSearchParams(hash.slice(1)).get('route')?.split(',').filter(Boolean) ?? [],[hash]);
  const [list,setList] = useState<Entry[]>([]);
  const [map,setMap] = useState<Catalog>();
  const [revision,refresh] = useState(0);
  const [state,setState] = useState('LOADING');
  const [size,setSize] = useState(4);
  const [selected,select] = useState('');
  const [edge,setEdge] = useState(route.length?'@route':'');
  const [direction,setDirection] = useState('');
  const [coverage,setCoverage] = useState('');
  const [age,setAge] = useState('');
  const [text,search] = useState('');
  const [annotated,annotate] = useState(true);
  const [roi,showRoi] = useState(true);
  const [useGrid,setGrid] = useState(false);
  const [drafts,setDrafts] = useState<Record<string,Draft|undefined>>({});
  const [preview,setPreview] = useState<{key:string;shape:Geometry}|null>(null);
  const {tiles,low,setLow,setVisible,retry} = useWall();

  useEffect(()=>{
    const controller = new AbortController();
    const get = async (url:string) => {
      const res = await fetch(url,{signal:controller.signal,cache:'no-store'});
      if (!res.ok) throw Error(String(res.status));
      return res.json();
    };
    setState('LOADING');
    get(endpoint).then((cameras:Entry[])=>{
      if (controller.signal.aborted) return;
      setList([...cameras].sort((a,b)=>Number(b.source_type==='REPLAY')-Number(a.source_type==='REPLAY')));
      setState('OK');
    }).catch(e=>{if (!controller.signal.aborted) {
      setList([]);
      setState(['403','429'].includes(e.message)?e.message:'OFFLINE');
    }});
    get(API_BASE_URL+'/api/v2/dispatch/console?mode=OBSERVE').then(data=>{
      if (!controller.signal.aborted) setMap(data);
    }).catch(()=>{if(!controller.signal.aborted) setMap(undefined);});
    return ()=>controller.abort();
  },[revision]);

  const edges = edge==='@route'?route:edge?[edge]:[];
  const filtered = list.filter(c=>matches(c,tiles[c.id],{direction,coverage,age,edges,text}));
  const index = Math.max(0, filtered.findIndex(c=>c.id===selected));
  const offset = Math.floor(index/size)*size;
  const visible = filtered.slice(offset,offset+size);
  const pageIds = JSON.stringify(visible.map(c=>c.id));
  useEffect(()=>{setVisible(visible);},[pageIds,list,setVisible]);
  const current = filtered[index];
  const tile = current && tiles[current.id];
  const review = tile?.frame?.coverage;
  const key = current?.id + ':' + review?.roi_version;
  useEffect(()=>setPreview(null),[key]);
  const draft = drafts[key];
  const status = (c:Entry) => !allowed(c)?'LINK':tiles[c.id]?.status ??
    (c.health.http_status===403?'403':c.health.http_status===429?'429':c.health.freshness==='STALE'?'STALE':
    visible.includes(c)?'LOADING':'UNKNOWN');
  const label = (s:string)=>tr(states[s] ?? s);
  const clear = ()=>{setEdge('');setCoverage('');setAge('');setDirection('');search('');};
  const options = (title:string,value:string,change:(s:string)=>void,values:string[]) =>
    <select aria-label={tr(title)} value={value} onChange={e=>change(e.target.value)}>
      <option value="">{tr(title)}</option>
      {values.map(v=><option key={v} value={v}>{label(v)}</option>)}
    </select>;
  const page = current?.public?.page;
  const fallback = list.find(c=>c.id===current?.fallback_id && c.source_type==='REPLAY') ??
    list.find(c=>c.source_type==='REPLAY' && allowed(c));
  const edgeIds = [...new Set([...list.map(c=>c.registered_edge).filter((id):id is string=>!!id),...Object.keys(map?.edges ?? {})])];
  return <div className="cw">
    <header>
      <div><h1><Cctv size={23}/>{tr('Camera wall')}</h1>
        <small>{tr('Read only')} · {tr('Camera registry')} · {filtered.length} / {list.length}</small>
      </div>
      <div className="cw-actions">
        <label><input type="checkbox" checked={low} onChange={e=>setLow(e.target.checked)}/> {tr('Low bandwidth')}</label>
        <button onClick={()=>{ list.forEach(c=>retry(c.id));refresh(r=>r+1); }}><RefreshCw size={14}/>{tr('Refresh catalog')}</button>
      </div>
    </header>
    {state!=='OK' && <p role="status">{label(state)}</p>}
    {list.some(c=>c.configuration_error) && <p role="alert">{tr('Remote configuration unavailable. Replay only.')}</p>}
    <div className="cw-body">
      <section className="cw-panel cw-registry">
        <div className="cw-actions"><h2>{tr('Camera registry')}</h2><button onClick={clear}>{tr('Reset filters')}</button></div>
        <RegistryMap catalog={map} cameras={filtered} edges={edges} selected={current?.id} choose={select}/>
        <input type="search" aria-label={tr('Find camera')} placeholder={tr('Find camera')} value={text} onChange={e=>search(e.target.value)}/>
        <select aria-label={tr('Route or segment')} value={edge} onChange={e=>setEdge(e.target.value)}>
          <option value="">{tr('All route segments')}</option>
          {!!route.length && <option value="@route">{tr('Dispatch route snapshot')}</option>}
          {edgeIds.map(id=><option key={id}>{id}</option>)}
        </select>
        <div className="cw-filters">
          {options('Direction',direction,setDirection,['EB','WB','NB','SB','UNKNOWN'])}
          {options('Coverage',coverage,setCoverage,['METRIC','PROXY_ONLY','UNKNOWN'])}
          {options('Freshness',age,setAge,['REPLAY','FRESH','STALE','UNKNOWN'])}
        </div>
        <div className="cw-list">
          {filtered.map((c,i)=><button key={c.id} aria-pressed={current?.id===c.id} onClick={()=>select(c.id)}>
            <b>{i+1}</b><span>{tr(c.name)}<small>{c.id} · {label(status(c))}</small></span>
          </button>)}
        </div>
        {!current && state==='OK' && <p role="status">{tr('No matching cameras')}</p>}
      </section>
      <div className="cw-content">
        <div className="cw-tools">
          <div role="group" aria-label={tr('Wall layout')}>
            {[1,4,9].map(n=><button key={n} aria-label={n+' '+tr('tiles')} aria-pressed={size===n} onClick={()=>setSize(n)}>{Math.sqrt(n)}×{Math.sqrt(n)}</button>)}
          </div>
          <div role="group" aria-label={tr('Preview mode')}>
            <button aria-pressed={!annotated} onClick={()=>annotate(false)}>{tr('Plain preview')}</button>
            <button aria-pressed={annotated} onClick={()=>annotate(true)}>{tr('Annotated')}</button>
          </div>
          <label><input type="checkbox" checked={roi} disabled={!annotated} onChange={e=>showRoi(e.target.checked)}/> ROI</label>
          {filtered.length>size && <div>
            <button disabled={!offset} onClick={()=>select(filtered[offset-size].id)}>{tr('Previous')}</button>
            <button disabled={offset+size>=filtered.length} onClick={()=>select(filtered[offset+size].id)}>{tr('Next')}</button>
          </div>}
        </div>
        <div className={'cw-grid cw-size-'+size}>
          {Array.from({length:size},(_,i)=>{
            const c = visible[i];
            if (!c) return <div className="cw-empty" key={i} aria-hidden="true">{tr('Empty tile')}</div>;
            const item = measurements(c,tiles[c.id],useGrid), frame = allowed(c)?item?.frame:undefined;
            const stamp = frame?.source_type==='REPLAY' && frame.traffic_observation?.media_time_s==null ?
              undefined : item?.history[item.history.length-1];
            const drawing = c===current && preview?.key===key ? preview.shape : drafts[c.id+':'+frame?.coverage?.roi_version]?.annotations;
            const image = frame && drawing && frame.coverage ? {...frame,coverage:{...frame.coverage,geometry:drawing}}:frame;
            return <button key={c.id} className="cw-tile" aria-pressed={current===c} onClick={()=>select(c.id)}
              aria-label={tr('Select camera')+' '+c.id} data-state={status(c)}>
              <div className="cw-tile-head"><span>{offset+i+1} · {c.id}</span><b>{label(status(c))}</b></div>
              <div className="cw-image">
                {image?.preview_png ? <PreviewImage frame={image} overlay={annotated&&roi} vehicles={annotated}/> :
                  <><MonitorOff size={24}/><span>{allowed(c)?label(status(c)):tr('Redisplay unavailable')}</span></>}
              </div>
              <div className="cw-tile-foot">
                <span>{tr(useGrid && fixture(c)?'Test blocks':'Count')} {frame?stamp?.count ?? '—':'—'}</span>
                <span>{tr('Occupancy')} {percent(frame?stamp?.occupancy:null)}</span>
                <span>{drawing && annotated && roi ? tr('ROI draft') : frame?stamp?.stamp ?? '—':'—'}</span>
              </div>
            </button>;
          })}
        </div>
        {current && <div className="cw-detail cw-panel">
          <section>
            <h2>{tr(current.name)}</h2>
            <small>{current.id} · {current.attribution}</small>
            {allowed(current) && current.source_type!=='REPLAY' && <small>{tr('Full-frame privacy-blurred camera preview')}</small>}
            <p role="status">{label(status(current))} · {label(tile?.coverage ?? current.coverage_status)} · {label(current.registered_direction ?? 'UNKNOWN')}</p>
            <small>{current.registered_edge ?? tr('No reviewed segment')} · {current.source_type}</small>
            {fixture(current) && <label><input type="checkbox" checked={useGrid} onChange={e=>setGrid(e.target.checked)}/>
              {tr('Use T101 block measurements for replay')}</label>}
            {(!useGrid || !fixture(current)) && tile?.frame?.traffic_observation?.quality_flags.length ?
              <small>{tile.frame.traffic_observation.quality_flags.join(' · ')}</small> : null}
            <div className="cw-actions">
              {allowed(current) && <Link to={'/digital-twin?camera='+encodeURIComponent(current.id)}>{tr('Focus in 3D')} ↗</Link>}
              {page?.startsWith('https://') && <a href={page} target="_blank" rel="noreferrer">{tr('Source page')} <ExternalLink size={13}/></a>}
              {current.source_type!=='REPLAY' && fallback && <button onClick={()=>{clear();select(fallback.id);}}>{tr('Use demo replay')}</button>}
            </div>
            {allowed(current) && review?.geometry && review.image_size && tile?.frame?.preview_png &&
              <RoiEditor key={key} id={current.id} version={review.roi_version} original={review.geometry} size={review.image_size}
                draft={draft} preview={shape=>{setPreview(shape?{key,shape}:null);annotate(true);showRoi(true);}}
                save={value=>setDrafts(old=>({...old,[key]:value}))}/>}
          </section>
          {allowed(current) ? <History camera={current} tile={measurements(current,tile,useGrid)}/> :
            <p>{tr('No display rights. Open the public page or choose the labeled demo replay.')}</p>}
        </div>}
      </div>
    </div>
  </div>;
}
