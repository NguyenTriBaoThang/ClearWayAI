import { readPreference } from '@/services/preferences';
import { LanguageSwitch, useTranslation } from '@/i18n/Language';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { API_BASE_URL, fetchSystemStatus, requestJSON } from '../services/api';
import type { SystemStatus } from '../types';

type Bridge = { transport: string; connected: boolean; mode: string; watchdog_ok: boolean; mmu_ok: boolean };
export const SettingsPage = () => {
  const tr = useTranslation();
  const [status, setStatus] = useState<SystemStatus>();
  const [bridge, setBridge] = useState<Bridge>();
  const [loading, setLoading] = useState(true);
  const [refresh, check] = useState(0);
  const [speed, setSpeed] = useState(readPreference('clearway.speed') ?? '1');
  const [screen, setScreen] = useState(readPreference('clearway.view') ?? '3D');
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
        <h1>{tr('Settings and diagnostics')}</h1>
        <button disabled={loading} onClick={() => check((v) => v + 1)}>
          {tr('Refresh status')}
        </button>
      </div>
      <section>
        <h2>{tr('Language')}</h2>
        <div className="work-actions"><LanguageSwitch />{tr('Applies immediately on this browser.')}</div>
      </section>
      <section>
        <h2>{tr('Dashboard preferences')}</h2>
        <div className="work-actions">
          <label>
            {tr('Default view')}{' '}
            <select value={screen} onChange={(e) => setScreen(e.target.value)}>
              <option value="3D">{tr('3D Digital Twin')}</option>
              <option value="CORRIDOR_2D">{tr('2D Corridor')}</option>
            </select>
          </label>
          <label>
            {tr('Playback')}{' '}
            <select value={speed} onChange={(e) => setSpeed(e.target.value)}>
              {[0.5, 1, 2, 5].map((n) => (
                <option key={n} value={n}>
                  {n}×
                </option>
              ))}
            </select>
          </label>
          <button onClick={save}>{tr('Save preferences')}</button>
          <Link to="/dashboard">{tr('Open dashboard →')}</Link>
        </div>
        <p role="status">{tr(notice)}</p>
      </section>
      <section>
        <h2>{tr('API and safety · read only')}</h2>
        <a href={API_BASE_URL + '/docs'} target="_blank" rel="noreferrer">
          {API_BASE_URL}/docs
        </a>
        {loading ? (
          <p>{tr('Checking services…')}</p>
        ) : status ? (
          <>
            <div className="work-stats">
              <div>
                API<b>{tr(status.status)}</b>
              </div>
              <div>
                {tr('Mode')}<b>{tr(status.mode)}</b>
              </div>
              <div>
                {tr('Data source')}<b>{tr(status.data_provenance)}</b>
              </div>
              <div>
                {tr('Public control')}
                <b>{status.public_signal_control_permitted ? tr('Review configuration') : tr('Disabled')}</b>
              </div>
            </div>
            <small>{tr('Server timestamp ·')} {status.timestamp}</small>
          </>
        ) : (
          <p role="alert">{tr('API unavailable. Check the server and VITE_API_BASE_URL, then refresh.')}</p>
        )}
        {!loading && (
          <p>
            {tr('Hardware bridge ·')}{' '}
            {bridge
              ? bridge.transport +
                ' / ' +
                tr(bridge.mode) +
                ' · ' +
                (bridge.connected ? tr('Connected') : tr('Disconnected'))
              : tr('Unknown')}
          </p>
        )}
        {bridge?.connected && (
          <p>
            {tr('Watchdog')} {bridge.watchdog_ok ? tr('OK') : tr('Check required')} · MMU{' '}
            {bridge.mmu_ok ? tr('OK') : tr('Check required')}
          </p>
        )}
      </section>
      <section id="help">
        <h2>{tr('Help and shortcuts')}</h2>
        <p>
          {tr('Use the dashboard toolbar to pause the demo before stepping. Open the 2D corridor and choose HCMC routes to inspect the graph. Expand Camera sources below the dashboards to check replay availability.')}
        </p>
        <p>
          {tr('On the 3D map, drag to orbit, scroll to zoom and select a junction or ROI marker. The camera and SUMO clocks run independently.')}
        </p>
        <p>
          {tr('Use Traffic simulation for server sessions and Experiments for paired SUMO replays. Local UI preferences cannot change the safety mode.')}
        </p>
      </section>
    </div>
  );
};
