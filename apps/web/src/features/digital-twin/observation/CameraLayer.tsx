import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from '@/i18n/Language';
import { API_BASE_URL } from '@/services/api';
import type { CameraClip } from '../hcmcModel';
import grid from '../observationGrid.json';
import { decode, type Camera, type Layer, type Packet, type Sample } from './model';
import { ObservationView } from './ObservationView';

const endpoint = API_BASE_URL + '/api/v2/cameras';

function useCamera(camera?: Camera) {
  const [current, setCurrent] = useState<Sample>();
  useEffect(() => {
    setCurrent(undefined);
    if (!camera) return;
    let active = true, retry: number, expiry: number;
    const controller = new AbortController();
    const empty = { source: camera.id, mode: 'AUTHORIZED_READ_ONLY', clock: '—', status: 'UNAVAILABLE' };
    async function poll() {
      const start = performance.now();
      let delay = 2000;
      try {
        const res = await fetch(endpoint + '/' + encodeURIComponent(camera!.id) + '/observation', {
          cache: 'no-store', signal: controller.signal,
        });
        if (!res.ok) throw Error('Camera unavailable');
        const packet: Packet = await res.json();
        if (!active) return;
        const elapsed = performance.now() - start;
        const sample = decode(camera!, packet, elapsed);
        setCurrent(sample);
        clearTimeout(expiry);
        if (sample.roi) {
          expiry = window.setTimeout(() => setCurrent({ ...empty, clock: sample.clock, status: 'STALE' }),
            Math.max(0, (packet.fresh_for_s ?? 0)*1000 - elapsed));
        }
        delay = Math.max(50, packet.sample_after_ms ?? (packet.retry_after_s ?? 1) * 1000);
      } catch {
        if (active) {
          clearTimeout(expiry);
          setCurrent(empty);
        }
      }
      if (active) retry = window.setTimeout(poll, delay);
    }
    void poll();
    return () => {
      active = false;
      controller.abort();
      clearTimeout(expiry);
      clearTimeout(retry);
    };
  }, [camera]);
  return camera && current?.source === camera.id ? current : undefined;
}

function reviewed(clip: CameraClip, frame: number, session: number, test: boolean): Sample {
  const clock = frame / clip.fps;
  const label = clip.samples.find(row => row.frame === frame);
  const base = {source:clip.source_id, mode:clip.mode, clock:clock.toFixed(3) + ' s', roi:clip.roi,
    count:label?.count, status:'BLOCKED_DATA'};
  if (!test) return base;
  const row = grid.frames[frame];
  if (clip.source_id !== grid.source || grid.mode !== clip.mode || grid.roi_version !== clip.roi_version ||
    clip.clip_sha256 !== grid.clip_sha256 || grid.fps !== clip.fps || row?.ground.clock_s !== clock)
    return {...base, status:'UNAVAILABLE', count:undefined, roi:undefined};
  const ground = { ...row.ground, tracks: row.ground.tracks.map(track => ({
    ...track, id: [clip.source_id, 'grid', session, track.id].join('/'),
  })) } as Layer;
  return { ...base, mode:'TEST_GRID', count:row.count, occupancy:row.occupancy, status:ground.status, ground };
}

export function CameraLayer({ clip, frame, session, target, source, change }: {
  clip: CameraClip; frame: number; session: number; target: HTMLElement; source: string; change: (s: string) => void;
}) {
  const tr = useTranslation();
  const remote = source === 'api' || source.startsWith('api/');
  const [sources, setSources] = useState<Camera[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!remote) return;
    const controller = new AbortController();
    setSources(undefined);
    setFailed(false);
    fetch(endpoint, {cache:'no-store', signal: controller.signal})
      .then(res => { if (!res.ok) throw Error(); return res.json(); })
      .then((items: Camera[]) => {
        if (!controller.signal.aborted) setSources(items.filter(c =>
          c.source_type === 'SNAPSHOT' || c.source_type === 'VIDEO'));
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [remote]);
  const camera = sources?.find(c => source === 'api/' + c.id);
  const sample = useCamera(camera);
  const selection = remote ? sample : reviewed(clip, frame, session, source === 'grid');
  const notice = failed ? 'Camera catalog unavailable' : sources?.length === 0 ? 'No authorized cameras' :
    !sources || camera ? 'Waiting for camera data' : 'Choose a camera';
  return <>
    <section className="obs-picker">
      <label>{tr('Observation source')}
        <select value={remote ? 'api' : source} onChange={e=>change(e.target.value)}>
          <option value="review">{tr('Reviewed ROI')}</option>
          <option value="grid">{tr('Test grid · Synthetic clip')}</option>
          <option value="api">{tr('Authorized cameras')}</option>
        </select>
      </label>
      {remote && !!sources?.length && <select aria-label={tr('Choose a camera')} value={source} onChange={e=>change(e.target.value)}>
        <option value="api">{tr('Choose a camera')}</option>
        {sources.map(c => <option key={c.id} value={'api/'+c.id}>{c.name}</option>)}
      </select>}
      <p>{tr(remote ? 'Capture time in UTC · Read only' : 'Clip time is independent of SUMO. A dash means unknown.')}</p>
    </section>
    {createPortal(<div className="obs-overlay">
      {selection ? <ObservationView sample={selection}/> : <div className="obs-card">{tr(notice)}</div>}
    </div>, target)}
  </>;
}
