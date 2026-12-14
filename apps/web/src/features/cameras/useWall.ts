import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL } from '@/services/api';
import { accept, allowed, fail, WallQueue, type Entry, type Frame, type Tile } from './wall';

export const endpoint = API_BASE_URL + '/api/v2/cameras';

export function useWall() {
  const [tiles, setTiles] = useState<Record<string,Tile>>({});
  const [low, setLow] = useState(false);
  const [visible, setVisible] = useState<Entry[]>([]);
  const queue = useRef(new WallQueue());
  useEffect(() => {
    let stopped = false;
    const scheduler = queue.current;
    const cameras = visible.filter(allowed);
    const ids = cameras.map(c => c.id);
    async function read(id: string, signal: AbortSignal) {
      const camera = cameras.find(c => c.id === id)!;
      const start = performance.now();
      const controller = new AbortController();
      const abort = () => controller.abort();
      signal.addEventListener('abort',abort);
      const timeout = window.setTimeout(abort,camera.source_type==='REPLAY'?45000:15000);
      const update = (next: (last?: Tile)=>Tile) => {
        if (!stopped && !signal.aborted) setTiles(old => ({...old, [id]:next(old[id])}));
      };
      try {
        const response = await fetch(endpoint + '/' + encodeURIComponent(id) + '/observation?include_preview=true',
          {signal:controller.signal, cache:'no-store'});
        if (!response.ok) {
          update(last => fail([403,429].includes(response.status) ? String(response.status) : 'OFFLINE', last));
          if (response.status === 403) return Infinity;
          const retry = response.headers.get('Retry-After');
          const delay = retry && !Number.isFinite(+retry) ? Date.parse(retry)-Date.now() : Number(retry)*1000;
          return Math.max(5000, delay || 0);
        }
        const frame: Frame = await response.json();
        const now = performance.now();
        update(last => accept(camera,frame,start,now,last));
        if (frame.status === 'FORBIDDEN' || frame.http_status === 403) return Infinity;
        return Math.max(frame.sample_after_ms ?? (frame.retry_after_s ?? 1)*1000,
          ['OK','DUPLICATE'].includes(frame.status) ? 0 : 5000);
      } catch {
        update(last => fail('OFFLINE',last));
        return 5000;
      } finally {
        clearTimeout(timeout);
        signal.removeEventListener('abort',abort);
      }
    }
    function tick() {
      const now = performance.now();
      setTiles(old => {
        let next = old;
        for (const [id,tile] of Object.entries(old)) {
          if (tile.deadline && (now >= tile.deadline || (tile.frame && !ids.includes(id)))) {
            if (old === next) next = {...old};
            next[id] = now >= tile.deadline ? fail('STALE',tile) : { ...tile, frame:undefined };
          }
        }
        return next;
      });
      scheduler.poll(document.hidden ? [] : ids,low,now,read);
    }
    tick();
    const timer = window.setInterval(tick,150);
    document.addEventListener('visibilitychange',tick);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange',tick);
      scheduler.close();
    };
  }, [visible, low]);
  return {tiles, setVisible, low, setLow, retry:(id:string)=>queue.current.retry(id)};
}
