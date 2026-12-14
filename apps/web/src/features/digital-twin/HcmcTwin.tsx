import { useTranslation } from '@/i18n/Language';
import { useSearchParams } from 'react-router-dom';
import { useEffect, useMemo, useRef, useState } from 'react';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { Group } from 'three';
import { Camera, Hospital, MapPin, Pause, Play, Video } from 'lucide-react';
import { colors, registration, signalAt } from './hcmcModel';
import type { CameraClip, Footprints, Twin, XY } from './hcmcModel';
import { mountTwin } from './hcmcScene';
import { CameraLayer } from './observation/CameraLayer';
import type { Metrics, Playback } from './hcmcScene';
import './hcmc.css';

function ReplayCamera({ clip, review, selected, target, source, change }: {
  clip: CameraClip; review: number; selected: number; target: HTMLElement | null;
  source: string; change: (source: string) => void;
}) {
  const tr = useTranslation();
  const [frame, setFrame] = useState(review);
  const [running, play] = useState(false);
  const [session, newSession] = useState(0);
  useEffect(() => {
    setFrame(review);
    play(false);
    newSession(n => n+1);
  }, [selected, review, source]);
  useEffect(() => {
    if (!running) return;
    const start = performance.now() - frame / clip.fps * 1000;
    let previous = frame;
    const timer = window.setInterval(() => {
      const tick = Math.floor((performance.now() - start) * clip.fps / 1000);
      if (Math.floor(tick / clip.frames.length) !== Math.floor(previous / clip.frames.length))
        newSession(n => n+1);
      previous = tick;
      setFrame(tick % clip.frames.length);
    }, 500 / clip.fps);
    return () => clearInterval(timer);
  }, [clip, running]);
  const label = clip.samples.find((s) => s.frame === frame);
  const points = (list: XY[]) => list.map(([x, y]) => `${x + 0.5},${y + 0.5}`).join(' ');
  return (
    <>
    {target && <CameraLayer clip={clip} frame={frame} session={session} target={target} source={source} change={change}/>}
    {!source.startsWith('api') && <section className="hcm-camera" aria-label={tr('Camera ROI')}>
      <div className="hcm-label">
        <Video size={15} /> {tr('Camera · Synthetic replay')}
      </div>
      <h3>{tr('Upper lane · ROI v')}{clip.roi_version}</h3>
      <div className="hcm-feed">
        <img alt={tr('ClearWay synthetic two-lane video')} src={`data:image/png;base64,${clip.frames[frame]}`} />
        <svg
          viewBox={`0 0 ${clip.imageSize.join(' ')}`}
          strokeWidth=".4"
          aria-label={tr('Upper lane and virtual stop line')}
        >
          <polygon points={points(clip.roi.road_surface)} stroke="#49e7ff" fill="#00dcff2b" />
          {clip.roi.static_masks.map((mask, i) => (
            <polygon key={i} points={points(mask)} fill="#b179ff99" />
          ))}
          <polyline stroke="#ffca62" points={points(clip.roi.stop_line)} />
        </svg>
        <span>{label ? `${label.count} ${tr('vehicle')} · ${tr(label.state)}` : tr('Unlabeled · Unknown')}</span>
      </div>
      <div className="hcm-tools">
        <button onClick={() => play(!running)}>{running ? tr('Pause clip') : tr('Play clip')}</button>
        <button
          onClick={() => {
            play(false);
            setFrame(review);
            newSession(n => n+1);
          }}
        >
          {tr('Seed frame')}
        </button>
        <small>{(frame / clip.fps).toFixed(2)} s</small>
      </div>
      <small>
        {clip.source_id} · {clip.edge}
        <br />
        {tr('Manual review')} {clip.review_date} {tr('· Flow unknown')}
      </small>
      <p>
        {tr('The camera marker links the demo ROI to the simulated approach. The clip has its own clock and shows no field traffic.')}
      </p>
    </section>}
    </>
  );
}

function Viewport({ twin, footprints, fleet }: { twin: Twin; footprints: Footprints; fleet: Group }) {
  const tr = useTranslation();
  const host = useRef<HTMLDivElement>(null);
  const state = useRef<Playback>({ time: 85, playing: true, speed: 1, view: 'overview' });
  const [view, setView] = useState('overview');
  const [playing, setPlaying] = useState(true);
  const [selection, select] = useState(0);
  const [observation, observe] = useState(false);
  const [source, setSource] = useState('review');
  const [params] = useSearchParams();
  const requested = params.get('camera');
  useEffect(() => {
    if (!requested) return;
    if (requested === twin.camera.source_id) focus('camera');
    else {
      observe(true);
      setSource('api/' + requested);
      state.current.hidden = true;
      simulate(false);
    }
  }, [requested, twin]);
  const [simulation, simulate] = useState(true);
  const [metrics, setMetrics] = useState<Metrics>({ time: 85, cars: 0, speed: undefined, fps: 0, calls: 0 });
  const [error, setError] = useState(false);
  const nodes = twin.graph.nodes;
  function focus(target: string) {
    const s = state.current;
    if (target === 'camera') {
      select((v) => v + 1);
      observe(true);
      setSource('review');
    }
    if (
      target === 'chase' &&
      !twin.trace.frames[Math.floor(s.time / twin.trace.step)]?.some((row) => row[0] === twin.trace.ev)
    )
      s.time =
        twin.trace.frames.findIndex((rows) => rows.some((r) => r[0] === twin.trace.ev)) * twin.trace.step;
    s.view = target;
    setView(target);
  }
  useEffect(() => {
    try {
      return mountTwin(host.current!, twin, footprints, fleet, state.current, setMetrics, () => focus('orbit'));
    } catch (e) {
      console.error(e);
      setError(true);
    }
  }, [twin, footprints, fleet]);
  const selected = nodes.find((n) => n.id === view);
  const crs = useMemo(() => registration(twin.graph), [twin]);
  const end = (twin.trace.frames.length - 1) * twin.trace.step;
  const button = (key: string, text: string) => (
    <button key={key} aria-pressed={view === key} onClick={() => focus(key)}>
      {tr(text)}
    </button>
  );
  return (
    <div className="hcm-twin" data-simulation={simulation} data-observation={observation}>
      <div className="hcm-viewport">
        <div className="hcm-tools">
          <button aria-pressed={simulation} onClick={() => {
            if (simulation) observe(true);
            state.current.hidden = simulation;
            simulate(!simulation);
          }}>{tr('Simulation')}</button>
          <button className="obs-toggle" aria-pressed={observation} onClick={() => {
            if (observation) {
              setSource('review');
              simulate(true);
              state.current.hidden = false;
            }
            observe(!observation);
          }}>{tr('Observation')}</button>
          {simulation && <>
          {button('overview', 'Overview')}
          {button('chase', 'Chase EV')}
          {button('orbit', 'Orbit')}
          <select
            aria-label={tr('Focus on junction')}
            value={selected?.id ?? ''}
            onChange={(e) => focus(e.target.value || 'overview')}
          >
            <option value="">{tr('Junctions')}</option>
            {nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {tr(n.name)} · {n.id}
              </option>
            ))}
          </select>
          <small>{tr('Drag to orbit · Scroll to zoom')}</small>
          </>}
        </div>
        <div className="hcm-world" ref={host}>
          {error && <p role="alert">{tr('WebGL unavailable. Enable hardware acceleration and reload.')}</p>}
          <div className="hcm-tag">
            {tr('SUMO · V2 replay')} <span>{metrics.cars} {tr('vehicles')}</span>
          </div>
          {selected && <div className="hcm-signals">
            <strong>{tr(selected.name)}</strong>
            <small>WGS84 · {crs.toWgs84(selected.center).map(n => n.toFixed(6)).join(', ')}</small>
            {selected.approaches.map(approach => {
              const light = signalAt(approach, metrics.time);
              return <div key={approach.edge} data-edge={approach.edge}>
                <span>{approach.edge.startsWith(twin.anchor.split('#')[0] + '#')
                  ? 'Điện Biên Phủ' : tr('Feeder') + ' ' + approach.edge}</span>
                <b data-light={light}>{tr(light === 'G' ? 'Green' : light === 'y' ? 'Yellow' : light === 'r' ? 'Red' : 'Unknown')}</b>
              </div>;
            })}
          </div>}
          {nodes.map((node, i) => (
            <div key={node.id}>
              <div className="hcm-pin node" data-pin={node.id}>
                <button aria-label={tr(node.name)} onClick={() => focus(node.id)}>
                  <b>J0{i + 1}</b> {node.id}
                </button>
              </div>
              <div className="hcm-pin gate" data-pin={'gate' + node.id}>
                <span>{tr('Entry gate')}</span>
              </div>
              <div className="hcm-pin exit" data-pin={'exit' + node.id}>
                <span>{tr('Exit')}</span>
              </div>
            </div>
          ))}
          <div className="hcm-pin camera" data-pin="camera" style={{ display: source.startsWith('api') ? 'none' : undefined }}>
            <button onClick={() => focus('camera')}>
              <Camera size={13} /> {tr('ROI 01')}
            </button>
          </div>
          <div className="hcm-pin destination" data-pin="scene">
            <button onClick={() => focus('scene')}>
              <MapPin size={13} /> {tr('Scene')}
            </button>
          </div>
          <div className="hcm-pin destination" data-pin="hospital">
            <button onClick={() => focus('hospital')}>
              <Hospital size={13} /> {tr('Hospital')}
            </button>
          </div>
          <div className="hcm-pin ev" data-pin="ev">
            <span>{tr('EV')}</span>
          </div>
          <small className="hcm-perf">
            {playing ? (tr(metrics.fps || '–')) + ' FPS' : tr('Paused')} · {metrics.calls} {tr('draws')}
          </small>
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
            {tr('© OpenStreetMap contributors')}
          </a>
        </div>
        <div className="hcm-tools hcm-timeline">
          <button
            aria-label={playing ? tr('Pause SUMO') : tr('Play SUMO')}
            onClick={() => {
              state.current.playing = !playing;
              setPlaying(!playing);
            }}
          >
            {playing ? <Pause size={15} /> : <Play size={15} />}
          </button>
          <b>{metrics.time.toFixed(1)} s</b>
          <input
            type="range"
            aria-label={tr('SUMO time')}
            min={0}
            max={end}
            step={twin.trace.step}
            value={metrics.time}
            onChange={(e) => {
              state.current.time = Number(e.target.value);
            }}
          />
          <select
            aria-label={tr('SUMO playback speed')}
            defaultValue="1"
            onChange={(e) => {
              state.current.speed = Number(e.target.value);
            }}
          >
            {[0.5, 1, 2, 4].map((n) => (
              <option key={n} value={n}>
                {n}×
              </option>
            ))}
          </select>
        </div>
        <div className="hcm-legend">
          {Object.entries(colors).map(([name, color]) => (
            <span key={name}>
              <i style={{ background: color }} />
              {tr(name)}
            </span>
          ))}
        </div>
      </div>
      <aside>
        <ReplayCamera clip={twin.camera} review={twin.reviewFrame} selected={selection}
          target={observation ? host.current : null} source={source} change={setSource}/>
        {simulation && <section>
          <div className="hcm-label">SUMO · {twin.program}</div>
          <h3>{tr(selected?.name ?? (view === 'camera' ? 'ROI 01 · ' + twin.anchor : 'Điện Biên Phủ'))}</h3>
          {selected && (
            <p>
              {tr('Entry')} {selected.feeder} {tr('→ Exit')} {selected.downstream}
            </p>
          )}
          <p>{tr('Readiness unknown · No verified segment observations in this replay.')}</p>
          <div className="hcm-stat">
            <span>{tr('Ambulance')}</span>
            <b>{metrics.speed == null ? tr('Off route') : (metrics.speed * 3.6).toFixed(1) + tr(' km/h')}</b>
          </div>
          <div className="hcm-stat">
            <span>{tr('Scene / hospital')}</span>
            <b>
              {twin.run.scene_s} / {twin.run.arrival_s} s
            </b>
          </div>
          <small>
            {tr('Seed')} {twin.run.seed} · {twin.recorded.slice(0, 19)} UTC
            <br />
            {footprints.buildings.length} {tr('OSM building footprints')}
            <br />
            {tr('8 m extrusion · Illustrative trees and signal poles')}
            <br />
            <a href={import.meta.env.BASE_URL + 'twin/manifest.json'} target="_blank" rel="noreferrer">
              {tr('Map and 3D asset credits')}
            </a>
          </small>
        </section>}
      </aside>
    </div>
  );
}

export function HcmcTwin() {
  const tr = useTranslation();
  const [data, setData] = useState<[Twin, Footprints, Group]>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    async function get(file: string) {
      const response = await fetch(import.meta.env.BASE_URL + 'twin/' + file, {
        signal: controller.signal, cache: 'no-cache',
      });
      if (!response.ok) throw Error('Missing twin data');
      return response;
    }
    Promise.all([
      get('hcmc.json').then(res => res.json()),
      get('footprints.json').then(res => res.json()),
      get('fleet.glb').then(res => res.arrayBuffer()).then(bytes => new GLTFLoader().parseAsync(bytes, '')),
    ])
      .then(([twin, footprints, fleet]) => {
        const { graph } = twin;
        if (
          graph.projection !== footprints.projection ||
          String(graph.offset) !== String(footprints.offset) ||
          graph.nodes.some((node: Twin['graph']['nodes'][number]) => !node.approaches?.length) ||
          twin.trace.fleet.some((kind: string) => !fleet.scene.getObjectByName(kind)) ||
          twin.mode !== 'ISOLATED_SUMO' ||
          twin.camera.mode !== 'DEMO_FIXTURE'
        )
          throw Error('Unexpected provenance');
        if (!controller.signal.aborted) setData([twin, footprints, fleet.scene]);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, []);
  if (error)
    return <p role="alert">{tr('The pinned SUMO replay or map is unavailable. Check the twin data files.')}</p>;
  return data ? <Viewport twin={data[0]} footprints={data[1]} fleet={data[2]} /> : <p>{tr('Loading SUMO replay…')}</p>;
}
