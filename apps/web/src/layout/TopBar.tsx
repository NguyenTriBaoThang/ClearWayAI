import { LanguageSwitch, useTranslation } from '@/i18n/Language';
import { useState, useEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Bell, Settings, ShieldCheck } from 'lucide-react';
import { fetchHealth } from '../services/api';

import { useOperations } from '../features/dashboard/OperationsContext';

export function StreamStatus() {
  const tr = useTranslation();
  const { connectionStatus, latencyMs } = useOperations();
  return (
    <span title={tr('WebSocket connection to API')}>
      {connectionStatus === 'CONNECTED'
        ? tr('WS ONLINE') + (latencyMs ? ' · ' + latencyMs + ' ms' : '')
        : connectionStatus === 'SIMULATED'
          ? tr('WS SIMULATED')
          : tr('WS CONNECTING')}
    </span>
  );
}

export function TopBar() {
  const tr = useTranslation();
  const { pathname } = useLocation();
  const [realTime, setTime] = useState(new Date());
  const [online, setOnline] = useState<boolean>();
  const [latency, setLatency] = useState<number>();
  useEffect(() => {
    let alive = true;
    async function ping() {
      const start = performance.now();
      try {
        const health = await fetchHealth();
        if (alive) {
          setOnline(health.status === 'healthy');
          setLatency(Math.round(performance.now() - start));
        }
      } catch {
        if (alive) {
          setOnline(false);
          setLatency(undefined);
        }
      }
    }
    void ping();
    const check = window.setInterval(ping, 20000);
    const tick = window.setInterval(() => setTime(new Date()), 1000);
    return () => {
      alive = false;
      clearInterval(check);
      clearInterval(tick);
    };
  }, []);
  return (
    <header className="ops-header">
      <Link to="/" className="ops-brand">
        <img src="/logo.jpg" alt="" width="30" height="30" />
        <div>
          CLEARWAY AI<small>{tr('DIGITAL TWIN OPS')}</small>
        </div>
      </Link>
      <Link className="ops-context" to="/digital-twin" title={tr('Explore the four-junction replay')}>
        Điện Biên Phủ · <b>4</b> {tr('junctions')}
      </Link>
      <div className="ops-safety">
        <ShieldCheck size={15} /> {tr('SIMULATION ONLY')}
      </div>
      {pathname === '/dashboard' && (
        <span className="ops-demo" title="INT-0457 · AMB-339">
          {tr('DEMO FIXTURE')}
        </span>
      )}
      <Link to="/settings" className="ops-health" data-online={online}>
        {online === undefined ? tr('Checking API…') : online ? tr('API online · ') + latency + ' ms' : tr('API offline')}
      </Link>
      <time>{tr('Host UTC:')} {realTime.toISOString().slice(11, 19)}</time>
      <LanguageSwitch />
      <Link to="/dashboard#alerts" aria-label={tr('Dashboard alerts')}>
        <Bell size={17} />
      </Link>
      <Link to="/settings" aria-label={tr('Open settings')}>
        <Settings size={17} />
      </Link>
      <span className="ops-avatar" title={tr('Operator view')}>
        {tr('OP')}
      </span>
    </header>
  );
}
