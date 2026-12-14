import { useTranslation } from '@/i18n/Language';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import * as api from '../services/api';
import { useWebSocketStream } from '../services/websocket';
import type { SimulationItem, SimulationStepResult, SnapshotSummary } from '../types';

const scenarios = [
  'free_flow',
  'normal',
  'normal_emergency',
  'peak',
  'peak_emergency',
  'spillback',
  'spillback_emergency',
];

export const SimulationPage = () => {
  const tr = useTranslation();
  const [runs, setRuns] = useState<SimulationItem[]>([]);
  const [scenario, setScenario] = useState('normal');
  const [id, select] = useState('');
  const [tick, setTick] = useState<SimulationStepResult>();
  const [frames, setFrames] = useState<SnapshotSummary[]>([]);
  const [cursor, seek] = useState(0);
  const [playing, play] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [dt, setDt] = useState(1);
  const [live, setLive] = useState<number>();
  const lock = useRef(false);
  const { status } = useWebSocketStream({
    simulationId: id || undefined,
    onSnapshot: (data) => {
      if (id && typeof data.sim_time_sec === 'number') setLive(data.sim_time_sec);
    },
  });
  const active = runs.find((run) => run.simulation_id === id);
  const running = active?.status === 'RUNNING';
  const frame = frames[cursor];
  const record = frame ?? tick;
  const fail = (e: unknown) => {
    play(false);
    setError(e instanceof Error ? e.message : String(e));
  };

  async function perform(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (e) {
      fail(e);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function refresh() {
    const latest = await api.listSimulations();
    setRuns(latest);
    if (id && !latest.some((run) => run.simulation_id === id)) choose('');
  }
  useEffect(() => {
    void perform(refresh);
  }, []);
  function choose(next: string) {
    play(false);
    select(next);
    setTick(undefined);
    setFrames([]);
    seek(0);
    setLive(undefined);
  }
  async function start() {
    const run = await api.createSimulation('Corridor · ' + scenario, scenario);
    setRuns((prev) => [run, ...prev]);
    choose(run.simulation_id);
  }
  async function step() {
    const value = await api.stepSimulation(id, dt);
    setFrames([]);
    setTick(value);
    setRuns((prev) =>
      prev.map((r) => (r.simulation_id === id ? { ...r, total_steps: value.total_steps } : r)),
    );
  }
  useEffect(() => {
    if (!playing || !running || busy) return;
    const timer = setTimeout(() => void perform(step), dt * 1000);
    return () => clearTimeout(timer);
  }, [playing, running, busy, dt, id]);
  async function stop() {
    play(false);
    const stopped = await api.stopSimulation(id);
    setRuns((prev) => prev.map((r) => (r.simulation_id === id ? stopped : r)));
  }
  async function history(next: string) {
    choose(next);
    const data = await api.listSnapshots(next, 10000);
    setFrames(data.snapshots);
    seek(Math.max(0, data.snapshots.length - 1));
    if (data.returned_count < data.total_count)
      setError('Showing the first ' + data.returned_count + ' recorded steps.');
  }

  return (
    <div className="workspace">
      <div className="work-title">
        <div>
          <small>{tr('Simulation only · Synthetic corridor engine')}</small>
          <h1>{tr('Traffic simulation')}</h1>
        </div>
        <Link to="/digital-twin">{tr('Open SUMO 3D replay →')}</Link>
      </div>
      <p>
        {tr('Choose a route file and advance the local engine. Use')} <Link to="/experiments">{tr('Experiments')}</Link> {tr('for paired native SUMO runs.')}
      </p>
      <section>
        <div className="work-actions">
          <label>
            {tr('Scenario')}{' '}
            <select value={scenario} disabled={busy || playing} onChange={(e) => setScenario(e.target.value)}>
              {scenarios.map((s) => (
                <option key={s} value={s}>
                  {tr(s.replace(/_/g, ' '))}
                </option>
              ))}
            </select>
          </label>
          <button disabled={busy || playing} onClick={() => void perform(start)}>
            {tr('New run')}
          </button>
          <label>
            {tr('Step size')}{' '}
            <select value={dt} onChange={(e) => setDt(Number(e.target.value))}>
              {[0.1, 0.5, 1].map((n) => (
                <option key={n} value={n}>
                  {n} s
                </option>
              ))}
            </select>
          </label>
          <button disabled={!running || (!playing && busy)} onClick={() => play(!playing)}>
            {playing ? tr('Pause') : tr('Play')}
          </button>
          <button disabled={!running || busy || playing} onClick={() => void perform(step)}>
            {tr('Step')}
          </button>
          <button disabled={!running || busy} onClick={() => void perform(stop)}>
            {tr('Stop')}
          </button>
        </div>
        {error && <p role="alert">{tr(error)} {tr('· Check the API connection and simulation mode.')}</p>}
        <h2>
          {active
            ? active.scenario_id + ' · ' + id + ' · ' + tr(active.status)
            : tr('Create a run or select a recording')}
        </h2>
        <div className="work-stats">
          <div>
            {tr('Simulation time')}<b>{record ? record.sim_time_sec.toFixed(1) + ' s' : '—'}</b>
          </div>
          <div>
            {tr('Vehicles')}<b>{record?.active_vehicles_count ?? '—'}</b>
          </div>
          <div>
            {tr('Recorded steps')}<b>{tr(active?.total_steps ?? '—')}</b>
          </div>
          <div>
            {tr('Emergency vehicle')}
            <b>
              {record
                ? (frame?.emergency_active ?? tick?.emergency_vehicle_active)
                  ? tr('Active')
                  : tr('Inactive')
                : '—'}
            </b>
          </div>
        </div>
        <p>
          {tr('Stream ·')} {tr(status)}
          {live != null && tr(' · Last frame ') + live.toFixed(1) + ' s'}
        </p>
        {tick && !frame && (
          <p>
            {tr('Signal phase ·')}{' '}
            {Object.entries(tick.traffic_lights)
              .map(([name, n]) => name + ' = ' + n)
              .join(' / ')}
          </p>
        )}
        {frame && (
          <label>
            {tr('Recorded frame')} {cursor + 1} / {frames.length} {tr('· Phase')} {frame.current_phase}
            <input
              aria-label={tr('Recorded frame')}
              type="range"
              min={0}
              max={frames.length - 1}
              value={cursor}
              onChange={(e) => seek(Number(e.target.value))}
            />
          </label>
        )}
      </section>
      <section>
        <div className="work-title">
          <h2>{tr('Run history')}</h2>
          <button disabled={busy || playing} onClick={() => void perform(refresh)}>
            {tr('Refresh')}
          </button>
        </div>
        {!runs.length && <p>{tr('No runs loaded in this API session.')}</p>}
        {runs.map((r) => (
          <div className="work-row" key={r.simulation_id}>
            <button disabled={busy || playing} onClick={() => void perform(() => history(r.simulation_id))}>
              {r.simulation_id}
            </button>
            <span>
              {r.scenario_id} · {tr(r.status)} · {r.total_steps} {tr('steps')}
            </span>
            <small>{r.started_at}</small>
          </div>
        ))}
      </section>
    </div>
  );
};
