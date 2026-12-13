import { useState, useEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Bell, Settings, ShieldCheck } from 'lucide-react';
import { fetchHealth } from '../services/api';

import { useOperations } from '../features/dashboard/OperationsContext';

export function StreamStatus() {
  const { connectionStatus, latencyMs } = useOperations();
  return (
    <span title="WebSocket connection to API">
      {connectionStatus === 'CONNECTED'
        ? 'WS ONLINE' + (latencyMs ? ' · ' + latencyMs + ' ms' : '')
        : connectionStatus === 'SIMULATED'
          ? 'WS SIMULATED'
          : 'WS CONNECTING'}
    </span>
  );
}

export function TopBar() {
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
          CLEARWAY AI<small>DIGITAL TWIN OPS</small>
        </div>
      </Link>
      <Link className="ops-context" to="/digital-twin" title="Explore the four-junction replay">
        Điện Biên Phủ · <b>4</b> junctions
      </Link>
      <div className="ops-safety">
        <ShieldCheck size={15} /> SIMULATION ONLY
      </div>
      {pathname === '/dashboard' && (
        <span className="ops-demo" title="INT-0457 · AMB-339">
          DEMO FIXTURE
        </span>
      )}
      <Link to="/settings" className="ops-health" data-online={online}>
        {online === undefined ? 'Checking API…' : online ? 'API online · ' + latency + ' ms' : 'API offline'}
      </Link>
      <time>Host UTC: {realTime.toISOString().slice(11, 19)}</time>
      <Link to="/dashboard#alerts" aria-label="Dashboard alerts">
        <Bell size={17} />
      </Link>
      <Link to="/settings" aria-label="Open settings">
        <Settings size={17} />
      </Link>
      <span className="ops-avatar" title="Operator view">
        OP
      </span>
    </header>
  );
}
