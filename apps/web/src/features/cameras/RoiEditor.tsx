import {useState} from 'react';
import {useTranslation} from '@/i18n/Language';
import type { Coverage } from '../dashboard/CameraSources';
import {endpoint} from './useWall';

export type Geometry = NonNullable<Coverage['geometry']>;
export type Draft = {camera_id:string; base_version:number; annotations:Geometry & {pose_boxes:number[][]}};
export function RoiEditor({id, version, original, size, draft, preview, save}:{
  id:string; version:number; original:Geometry; size:[number,number]; draft?:Draft;
  preview:(g?:Geometry)=>void; save:(draft?:Draft)=>void;
}) {
  const tr = useTranslation();
  const [shape,setShape] = useState<Geometry>(draft?.annotations ?? original);
  const [editing,edit] = useState(false);
  const [region,setRegion] = useState('road_surface');
  const [point,setPoint] = useState(0);
  const [busy,setBusy] = useState(false);
  const [issue,fail] = useState(false);
  const polygons = [shape.road_surface,shape.stop_line,shape.downstream,...shape.static_masks];
  const names = ['road_surface','stop_line','downstream',...shape.static_masks.map((_,i)=>String(i))];
  const vertices = polygons[names.indexOf(region)];
  function move(axis:number, value:number) {
    const next = structuredClone(shape);
    const list = [next.road_surface,next.stop_line,next.downstream,...next.static_masks][names.indexOf(region)];
    list[point][axis] = Math.max(0,Math.min(size[axis]-1,Math.round(value)));
    setShape(next);
    preview(next);
    fail(false);
  }
  async function validate() {
    setBusy(true);
    fail(false);
    try {
      const {road_surface,stop_line,downstream,static_masks} = shape;
      const res = await fetch(endpoint + '/' + encodeURIComponent(id) + '/roi-preview?version=' + version,{
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({road_surface,stop_line,downstream,static_masks}),
      });
      if (!res.ok) throw Error();
      const validated:Draft = await res.json();
      save(validated);
      preview();
      edit(false);
    } catch { fail(true); }
    finally {setBusy(false);}
  }
  return <div className="cw-editor">
    {!editing && <button onClick={()=>{setShape(draft?.annotations ?? original);edit(true);}}>{tr('Edit ROI')}</button>}
    {editing && <fieldset disabled={busy}>
      <legend>{tr('ROI draft')} · {size.join(' × ')} px</legend>
      <label>{tr('Region')}<select value={region} onChange={e=>{setRegion(e.target.value);setPoint(0);}}>
        {names.map((name,i)=><option value={name} key={name}>{i < 3 ? tr(['Road surface','Stop line','Downstream'][i]) : tr('Static mask')+' '+(i-2)}</option>)}
      </select></label>
      <label>{tr('Vertex')}<select value={point} onChange={e=>setPoint(+e.target.value)}>
        {vertices.map((_,i)=><option key={i} value={i}>{i+1}</option>)}
      </select></label>
      {['X','Y'].map((name,i)=><label key={name}>{name}
        <input type="number" min="0" max={size[i]-1} value={vertices[point][i]} onChange={e=>move(i,+e.target.value)}/>
      </label>)}
      <button onClick={validate}>{tr('Validate and save draft')}</button>
      <button onClick={()=>{preview();edit(false);fail(false);}}>{tr('Cancel')}</button>
      {issue && <span role="alert">{tr('Check the polygon, source and ROI version.')}</span>}
    </fieldset>}
    {draft && !editing && <>
      <a download={id + '-roi-v' + (version+1) + '.json'}
        href={'data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(draft.annotations,null,2))}>
        {tr('Export annotations')}
      </a>
      <button onClick={()=>{save();setShape(original);}}>{tr('Discard draft')}</button>
    </>}
    <small>{tr('Draft overlays stay in this tab. Counts use the reviewed ROI.')}</small>
  </div>;
}
