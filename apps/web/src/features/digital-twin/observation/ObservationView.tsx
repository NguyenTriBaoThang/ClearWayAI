import { useId } from 'react';
import { OrthographicCamera, Vector3 } from 'three';
import { useTranslation } from '@/i18n/Language';
import type { XY } from '../hcmcModel';
import type { Layer, Sample } from './model';
import './observation.css';

function path(pts: XY[]) {
  return 'M' + pts.map(point => point.join(',')).join(' L') + ' Z';
}

// Local ground coordinates have no surveyed transform into the HCMC map.
// Project the plane, elevated glyphs and their stems with an independent camera.
function Ground({ layer }: { layer: Layer }) {
  const boundary = layer.boundary!;
  const xs = boundary.map(p => p[0]), ys = boundary.map(p => p[1]);
  const width = Math.max(...xs) - Math.min(...xs);
  const height = Math.max(...ys) - Math.min(...ys);
  const size = Math.max(width + height * 0.22, 2.4 * height + width * 0.45, 1);
  const x0 = Math.min(...xs) + width / 2, y0 = Math.min(...ys) + height / 2;
  const camera = new OrthographicCamera(-size/2, size/2, size/5, -size/5, 0.01, size * 5);
  camera.position.set(0.22 * size, size, size);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  function project([x, y]: XY, elevation = 0): XY {
    const pt = new Vector3(x-x0, elevation, y-y0).project(camera);
    return [240 + pt.x * 208, 102 - pt.y * 83.2];
  }
  const points = (list: XY[]) => list.map(p => project(p).join(',')).join(' ');
  return <svg className="obs-plot" viewBox="0 0 480 190" data-plane="local">
    <path d={[boundary, ...(layer.masks ?? [])].map(ring => path(ring.map(p => project(p)))).join(' ')}
      fillRule="evenodd" fill="#233852" stroke="#9580ce" strokeWidth="1.6"/>
    <polyline points={points(layer.stop ?? [])} stroke="#ffc376" strokeDasharray="4 3" fill="none" />
    {layer.tracks.map(track => {
      const last = track.points[track.points.length - 1];
      const [x, y] = project(last);
      const [, top] = project(last, size * 0.085);
      const uncertainty = Array.from({length: 40}, (_, i): XY => {
        const a = i * Math.PI / 20;
        return [last[0]+track.radius_m*Math.cos(a), last[1]+track.radius_m*Math.sin(a)];
      });
      return <g key={track.id} data-ghost={track.id}>
        <polyline points={points(track.points)} fill="none" stroke="#cfafff" strokeWidth="2.5" strokeDasharray="5 4"/>
        {track.points.map((p, i) => {
          const [cx,cy] = project(p);
          return <circle key={i} cx={cx} cy={cy} r="2.7" fill="#e7d9ff"/>;
        })}
        <polygon points={points(uncertainty)} fill="#d9aeff66" stroke="#e0baff"/>
        <line x1={x} y1={top} x2={x} y2={y} stroke="#e7d9ff" strokeWidth="2" />
        <path d={`M${x} ${top-9}l8 9-8 9-8-9Z`} stroke="#f8eeff" strokeWidth="2" fill="#a570e1" />
      </g>;
    })}
  </svg>;
}

function Heatmap({ sample }: { sample: Sample }) {
  const id = useId();
  const {road_surface: ring, static_masks: masks, stop_line: stop} = sample.roi!;
  const xs = ring.map(p => p[0]), ys = ring.map(p => p[1]);
  const w = Math.max(...xs)-Math.min(...xs), h = Math.max(...ys)-Math.min(...ys);
  const unit = Math.max(w,h)/100;
  const known = sample.occupancy != null || sample.count != null;
  const intensity = sample.occupancy ?? Math.min(1, (sample.count ?? 0) / 10);
  return <svg className="obs-plot" data-heat={known ? 'known' : 'unknown'}
    viewBox={[Math.min(...xs)-3*unit, Math.min(...ys)-3*unit,w+6*unit,h+6*unit].join(' ')}>
    <defs><clipPath id={id}><path clipRule="evenodd" d={[ring,...masks].map(path).join(' ')} /></clipPath></defs>
    <g clipPath={`url(#${id})`}>
      <polygon points={ring.join(' ')} fill={known ? '#f8a54f' : '#52637c'} fillOpacity={known ? 0.18+0.8*intensity : 0.45}/>
      <polyline points={stop.join(' ')} stroke="#ffcb70" strokeWidth={unit * 0.7} strokeDasharray={unit}/>
    </g>
    <polygon points={ring.join(' ')} fill="none" stroke="#c1a3ec" strokeWidth={unit * 0.45}/>
  </svg>;
}

const statusText: Record<string, string> = {
  BLOCKED_DATA: 'BLOCKED_DATA · No metric calibration',
  WAITING: 'Waiting for consecutive frames',
  AGGREGATE_ONLY: 'ROI summary only',
  STALE: 'Stale frame',
  OCCLUDED: 'View obstructed',
  UNAVAILABLE: 'Observation unavailable',
  TRACKING: 'Local ground plane',
};

export function ObservationView({ sample }: { sample: Sample }) {
  const tr = useTranslation();
  const percent = (n?:number|null) => n == null ? '—' : (n * 100).toFixed(1) + '%';
  const layer = sample.ground;
  const tracks = layer?.tracks ?? [];
  const grid = sample.mode === 'TEST_GRID';
  const status = sample.status;
  return <div className="obs-card" data-status={status}>
    <div className="obs-title">
      <strong>{tr(grid ? 'Test grid · Synthetic clip' : sample.mode === 'DEMO_FIXTURE' ? 'ROI · Synthetic clip' : 'Camera observation')}</strong>
      <time>{sample.clock}</time>
    </div>
    <small>{sample.source} · {sample.mode}</small>
    {layer?.boundary ? <Ground layer={layer}/> : sample.roi ? <Heatmap sample={sample}/> : null}
    <b className="obs-state">{tr(statusText[status] ?? status)}</b>
    <div className="obs-values">
      <span>{tr('Count')} <b>{sample.count ?? '—'}</b></span>
      <span>{tr('Occupancy')} <b>{percent(sample.occupancy)}</b></span>
      <span>{tr('Confidence')} <b>{percent(sample.confidence)}</b></span>
    </div>
    {layer?.check_rmse_m != null && <small>RMSE {layer.check_rmse_m.toFixed(3)} m
      {tracks.length > 0 && ' · ' + tr('Max. error radius') + ' ' + Math.max(...tracks.map(t=>t.radius_m)).toFixed(2) + ' m'}
    </small>}
    <small>{tr(grid ? 'Analytical grid only · No field location' :
      layer ? 'Camera coordinates only · No map alignment' : 'No projected tracks')}</small>
  </div>;
}
