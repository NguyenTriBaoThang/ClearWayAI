import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';
import { AdvisoryReceiver, type Advisory } from './networkFeed';

const empty: Advisory[] = [];
export function useNetworkAdvisories(area: string) {
  const [view, setView] = useState({ area: '', events: empty, connected: false });
  useEffect(() => {
    const receiver = new AdvisoryReceiver(area.split(','));
    let running = true;
    let expiry: number, retry: number;
    let pending: AbortController | undefined;
    function display() {
      clearTimeout(expiry);
      const { events, connected, nextMs } = receiver.read(performance.now());
      setView({ area, events, connected });
      if (Number.isFinite(nextMs)) expiry = window.setTimeout(display, Math.ceil(nextMs));
    }
    function offline() {
      pending?.abort();
      receiver.offline();
      display();
    }
    async function poll() {
      pending = new AbortController();
      const started = performance.now();
      const timeout = window.setTimeout(() => pending?.abort(), 2500);
      try {
        const response = await fetch(`${API_BASE_URL}/api/v2/dispatch/advisories?zones=${encodeURIComponent(area)}`,
          { cache: 'no-store', signal: pending.signal });
        if (!response.ok) throw new Error(String(response.status));
        const packet = await response.json();
        if (running && !pending.signal.aborted) receiver.accept(packet, started);
      } catch {
        receiver.offline();
      } finally {
        clearTimeout(timeout);
        if (running) {
          display();
          retry = window.setTimeout(poll, 1000);
        }
      }
    }
    window.addEventListener('offline', offline);
    void poll();
    return () => {
      running = false;
      clearTimeout(expiry); clearTimeout(retry);
      window.removeEventListener('offline', offline);
      pending?.abort();
    };
  }, [area]);
  return view.area === area ? view : { events: empty, connected: false };
}
