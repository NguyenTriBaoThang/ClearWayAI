import { useEffect, useRef, useState } from 'react';
import { Camera, Hospital, MapPin, Pause, Play, Video } from 'lucide-react';
import { colors } from './hcmcModel';
import type { CameraClip, Footprints, Twin, XY } from './hcmcModel';
import { mountTwin } from './hcmcScene';
import type { Metrics, Playback } from './hcmcScene';
import './hcmc.css';

function ReplayCamera({ clip, review, selected }: { clip: CameraClip; review: number; selected: number }) {
  const [frame, setFrame] = useState(review);
  const [running, play] = useState(false);
  useEffect(() => {
    setFrame(review);
    play(false);
  }, [selected, review]);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setFrame((f) => (f + 1) % clip.frames.length), 1000 / clip.fps);
    return () => clearInterval(timer);
  }, [clip, running]);
  const label = clip.samples.find((s) => s.frame === frame);
  const points = (list: XY[]) => list.map(([x, y]) => `${x + 0.5},${y + 0.5}`).join(' ');
  return (
    <section className="hcm-camera" aria-label="Camera ROI">
      <div className="hcm-label">
        <Video size={15} /> Camera · Synthetic replay
      </div>
      <h3>Upper lane · ROI v{clip.roi_version}</h3>
      <div className="hcm-feed">
        <img alt="ClearWay synthetic two-lane video" src={`data:image/png;base64,${clip.frames[frame]}`} />
        <svg
          viewBox={`0 0 ${clip.imageSize.join(' ')}`}
          strokeWidth=".4"
          aria-label="Upper lane and virtual stop line"
        >
          <polygon points={points(clip.roi.road_surface)} stroke="#49e7ff" fill="#00dcff2b" />
          {clip.roi.static_masks.map((mask, i) => (
            <polygon key={i} points={points(mask)} fill="#b179ff99" />
          ))}
          <polyline stroke="#ffca62" points={points(clip.roi.stop_line)} />
        </svg>
        <span>{label ? `${label.count} vehicle · ${label.state}` : 'Unlabeled · Unknown'}</span>
      </div>
      <div className="hcm-tools">
        <button onClick={() => play(!running)}>{running ? 'Pause clip' : 'Play clip'}</button>
        <button
          onClick={() => {
            play(false);
            setFrame(review);
          }}
        >
          Seed frame
        </button>
        <small>{(frame / clip.fps).toFixed(2)} s</small>
      </div>
      <small>
        {clip.source_id} · {clip.edge}
        <br />
        Manual review {clip.review_date} · Flow unknown
      </small>
      <p>
        The camera marker links the demo ROI to the simulated approach. The clip has its own clock and shows
        no field traffic.
      </p>
    </section>
  );
}

function Viewport({ twin, footprints }: { twin: Twin; footprints: Footprints }) {
  const host = useRef<HTMLDivElement>(null);
  const state = useRef<Playback>({ time: 85, playing: true, speed: 1, view: 'overview' });
  const [view, setView] = useState('overview');
  const [playing, setPlaying] = useState(true);
  const [selection, select] = useState(0);
  const [metrics, setMetrics] = useState<Metrics>({ time: 85, cars: 0, speed: undefined, fps: 0, calls: 0 });
  const [error, setError] = useState(false);
  const nodes = twin.graph.nodes;
  function focus(target: string) {
    const s = state.current;
    if (target === 'camera') select((v) => v + 1);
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
      return mountTwin(host.current!, twin, footprints, state.current, setMetrics, () => focus('orbit'));
    } catch (e) {
      console.error(e);
      setError(true);
    }
  }, [twin, footprints]);
  const selected = nodes.find((n) => n.id === view);
  const end = (twin.trace.frames.length - 1) * twin.trace.step;
  const button = (key: string, text: string) => (
    <button key={key} aria-pressed={view === key} onClick={() => focus(key)}>
      {text}
    </button>
  );
  return (
    <div className="hcm-twin">
      <div className="hcm-viewport">
        <div className="hcm-tools">
          {button('overview', 'Overview')}
          {button('chase', 'Chase EV')}
          {button('orbit', 'Orbit')}
          <select
            aria-label="Focus on junction"
            value={selected?.id ?? ''}
            onChange={(e) => focus(e.target.value || 'overview')}
          >
            <option value="">Junctions</option>
            {nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {n.name} · {n.id}
              </option>
            ))}
          </select>
          <small>Drag to orbit · Scroll to zoom</small>
        </div>
        <div className="hcm-world" ref={host}>
          {error && <p role="alert">WebGL unavailable. Enable hardware acceleration and reload.</p>}
          <div className="hcm-tag">
            SUMO · V2 replay <span>{metrics.cars} vehicles</span>
          </div>
          {nodes.map((node, i) => (
            <div key={node.id}>
              <div className="hcm-pin node" data-pin={node.id}>
                <button aria-label={node.name} onClick={() => focus(node.id)}>
                  <b>J0{i + 1}</b> {node.id}
                </button>
              </div>
              <div className="hcm-pin gate" data-pin={'gate' + node.id}>
                <span>Entry gate</span>
              </div>
              <div className="hcm-pin exit" data-pin={'exit' + node.id}>
                <span>Exit</span>
              </div>
            </div>
          ))}
          <div className="hcm-pin camera" data-pin="camera">
            <button onClick={() => focus('camera')}>
              <Camera size={13} /> ROI 01
            </button>
          </div>
          <div className="hcm-pin destination" data-pin="scene">
            <button onClick={() => focus('scene')}>
              <MapPin size={13} /> Scene
            </button>
          </div>
          <div className="hcm-pin destination" data-pin="hospital">
            <button onClick={() => focus('hospital')}>
              <Hospital size={13} /> Hospital
            </button>
          </div>
          <div className="hcm-pin ev" data-pin="ev">
            <span>EV</span>
          </div>
          <small className="hcm-perf">
            {playing ? (metrics.fps || '–') + ' FPS' : 'Paused'} · {metrics.calls} draws
          </small>
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
            © OpenStreetMap contributors
          </a>
        </div>
        <div className="hcm-tools hcm-timeline">
          <button
            aria-label={playing ? 'Pause SUMO' : 'Play SUMO'}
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
            aria-label="SUMO time"
            min={0}
            max={end}
            step={twin.trace.step}
            value={metrics.time}
            onChange={(e) => {
              state.current.time = Number(e.target.value);
            }}
          />
          <select
            aria-label="SUMO playback speed"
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
              {name}
            </span>
          ))}
        </div>
      </div>
      <aside>
        <ReplayCamera clip={twin.camera} review={twin.reviewFrame} selected={selection} />
        <section>
          <div className="hcm-label">SUMO · {twin.program}</div>
          <h3>{selected?.name ?? (view === 'camera' ? 'ROI 01 · ' + twin.anchor : 'Điện Biên Phủ')}</h3>
          {selected && (
            <p>
              Entry {selected.feeder} → Exit {selected.downstream}
            </p>
          )}
          <p>Readiness unknown · No verified segment observations in this replay.</p>
          <div className="hcm-stat">
            <span>Ambulance</span>
            <b>{metrics.speed == null ? 'Off route' : (metrics.speed * 3.6).toFixed(1) + ' km/h'}</b>
          </div>
          <div className="hcm-stat">
            <span>Scene / hospital</span>
            <b>
              {twin.run.scene_s} / {twin.run.arrival_s} s
            </b>
          </div>
          <small>
            Seed {twin.run.seed} · {twin.recorded.slice(0, 19)} UTC
            <br />
            {footprints.buildings.length} OSM footprints · Illustrative heights
          </small>
        </section>
      </aside>
    </div>
  );
}

export function HcmcTwin() {
  const [data, setData] = useState<[Twin, Footprints]>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    async function get(name: string) {
      const response = await fetch(import.meta.env.BASE_URL + 'twin/' + name + '.json', {
        signal: controller.signal,
      });
      if (!response.ok) throw Error('Missing twin data');
      return response.json();
    }
    Promise.all([get('hcmc'), get('footprints')])
      .then(([twin, footprints]) => {
        const { graph } = twin;
        if (
          graph.projection !== footprints.projection ||
          String(graph.offset) !== String(footprints.offset) ||
          twin.mode !== 'ISOLATED_SUMO' ||
          twin.camera.mode !== 'DEMO_FIXTURE'
        )
          throw Error('Unexpected provenance');
        if (!controller.signal.aborted) setData([twin, footprints]);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      });
    return () => controller.abort();
  }, []);
  if (error)
    return <p role="alert">The pinned SUMO replay or map is unavailable. Check the twin data files.</p>;
  return data ? <Viewport twin={data[0]} footprints={data[1]} /> : <p>Loading SUMO replay…</p>;
}
