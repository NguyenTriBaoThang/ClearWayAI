import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { API_BASE_URL, fetchSystemStatus, requestJSON } from '../services/api';
import type { SystemStatus } from '../types';

type Bridge = { transport: string; connected: boolean; mode: string; watchdog_ok: boolean; mmu_ok: boolean };
export const SettingsPage = () => {
  const [status, setStatus] = useState<SystemStatus>();
  const [bridge, setBridge] = useState<Bridge>();
  const [loading, setLoading] = useState(true);
  const [refresh, check] = useState(0);
  const [speed, setSpeed] = useState(localStorage.getItem('clearway.speed') ?? '1');
  const [screen, setScreen] = useState(localStorage.getItem('clearway.view') ?? '3D');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    let current = true;
    setLoading(true);
    Promise.allSettled([fetchSystemStatus(), requestJSON<Bridge>('/api/v1/hardware/status')]).then(
      ([system, hardware]) => {
        if (!current) return;
        setStatus(system.status === 'fulfilled' ? system.value : undefined);
        setBridge(hardware.status === 'fulfilled' ? hardware.value : undefined);
        setLoading(false);
      },
    );
    return () => {
      current = false;
    };
  }, [refresh]);
  function save() {
    try {
      localStorage.setItem('clearway.speed', speed);
      localStorage.setItem('clearway.view', screen);
      setNotice('Saved for the next dashboard visit.');
    } catch {
      setNotice('Browser storage is unavailable.');
    }
  }
  return (
    <div className="workspace">
      <div className="work-title">
        <h1>Settings and diagnostics</h1>
        <button disabled={loading} onClick={() => check((v) => v + 1)}>
          Refresh status
        </button>
      </div>
      <section>
        <h2>Dashboard preferences</h2>
        <div className="work-actions">
          <label>
            Default view{' '}
            <select value={screen} onChange={(e) => setScreen(e.target.value)}>
              <option value="3D">3D Digital Twin</option>
              <option value="CORRIDOR_2D">2D Corridor</option>
            </select>
          </label>
          <label>
            Playback{' '}
            <select value={speed} onChange={(e) => setSpeed(e.target.value)}>
              {[0.5, 1, 2, 5].map((n) => (
                <option key={n} value={n}>
                  {n}×
                </option>
              ))}
            </select>
          </label>
          <button onClick={save}>Save preferences</button>
          <Link to="/dashboard">Open dashboard →</Link>
        </div>
        <p role="status">{notice}</p>
      </section>
      <section>
        <h2>API and safety · read only</h2>
        <a href={API_BASE_URL + '/docs'} target="_blank" rel="noreferrer">
          {API_BASE_URL}/docs
        </a>
        {loading ? (
          <p>Checking services…</p>
        ) : status ? (
          <>
            <div className="work-stats">
              <div>
                API<b>{status.status}</b>
              </div>
              <div>
                Mode<b>{status.mode}</b>
              </div>
              <div>
                Data source<b>{status.data_provenance}</b>
              </div>
              <div>
                Public control
                <b>{status.public_signal_control_permitted ? 'Review configuration' : 'Disabled'}</b>
              </div>
            </div>
            <small>Server timestamp · {status.timestamp}</small>
          </>
        ) : (
          <p role="alert">API unavailable. Check the server and VITE_API_BASE_URL, then refresh.</p>
        )}
        {!loading && (
          <p>
            Hardware bridge ·{' '}
            {bridge
              ? bridge.transport +
                ' / ' +
                bridge.mode +
                ' · ' +
                (bridge.connected ? 'Connected' : 'Disconnected')
              : 'Unknown'}
          </p>
        )}
        {bridge?.connected && (
          <p>
            Watchdog {bridge.watchdog_ok ? 'OK' : 'Check required'} · MMU{' '}
            {bridge.mmu_ok ? 'OK' : 'Check required'}
          </p>
        )}
      </section>
      <section id="help">
        <h2>Help and shortcuts</h2>
        <p>
          Use the dashboard toolbar to pause the demo before stepping. Open the 2D corridor and choose HCMC
          routes to inspect the graph. Expand Camera sources below the dashboards to check replay
          availability.
        </p>
        <p>
          On the 3D map, drag to orbit, scroll to zoom and select a junction or ROI marker. The camera and
          SUMO clocks run independently.
        </p>
        <p>
          Use Traffic simulation for server sessions and Experiments for paired SUMO replays. Local UI
          preferences cannot change the safety mode.
        </p>
      </section>
    </div>
  );
};
