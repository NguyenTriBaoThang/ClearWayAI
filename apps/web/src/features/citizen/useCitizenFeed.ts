import { useEffect, useRef, useState } from 'react';
import { API_BASE_URL } from '../../services/api';
import { AdvisoryReceiver, type Snapshot, type Zone } from '../corridor/networkFeed';
import { demoPacket, V2XBridge, type Profile } from './bridge';

export type Example = { seed: Snapshot; start: number };
const endpoint = API_BASE_URL + '/api/v2/dispatch/advisories/citizen?zone=';

async function fetchPacket(zone: Zone, demo: boolean, signal: AbortSignal): Promise<Snapshot> {
  const res = await fetch(endpoint + zone + (demo ? '&demo=true' : ''), {
    cache: 'no-store', signal,
  });
  if (!res.ok) throw Error('Feed unavailable');
  return res.json();
}

export async function loadExample(signal: AbortSignal): Promise<Example> {
  const start = performance.now();
  const seed = await fetchPacket('node_b', true, signal);
  if (seed.source !== 'CITIZEN_DEMO' || seed.events.length !== 1) throw Error('Invalid example');
  return { start, seed };
}

// A new channel is mounted for each area, network profile or example session.
// Pending responses must never cross a subscription boundary.
export function useCitizenFeed(zone: Zone, profile: Profile, example: Example | null, revision: number) {
  const [channel] = useState(() => new V2XBridge(
    new AdvisoryReceiver([zone], example ? 'CITIZEN_DEMO' : 'DISPATCH_VMS'), profile,
  ));
  const [view, setView] = useState(() => channel.read(performance.now()));
  const [failed, setFailed] = useState(false);
  const current = useRef(revision);
  useEffect(() => {
    current.current = revision;
  }, [revision]);

  useEffect(() => {
    if (profile === 'offline') return;
    let running = true;
    let pending: AbortController | undefined;
    let retry: number;
    let tick: number;

    function display() {
      clearTimeout(tick);
      if (!running) return;
      const state = channel.read(performance.now());
      setView(state);
      tick = window.setTimeout(display, Math.min(200, Math.ceil(state.nextMs)));
    }
    function disconnect() {
      pending?.abort();
      channel.disconnect();
      setFailed(true);
      display();
    }
    async function poll() {
      const started = performance.now();
      const request = new AbortController();
      pending = request;
      const timeout = window.setTimeout(() => request.abort(), 2500);
      try {
        const packet = example
          ? demoPacket(example.seed, current.current, started - example.start)
          : await fetchPacket(zone, false, request.signal);
        if (!running || request.signal.aborted) return;
        channel.send(packet, started, performance.now());
        display();
        setFailed(false);
      } catch {
        if (running) disconnect();
      } finally {
        clearTimeout(timeout);
        if (running) retry = window.setTimeout(poll, 1000);
      }
    }
    window.addEventListener('offline', disconnect);
    document.addEventListener('visibilitychange', display);
    void poll();
    return () => {
      running = false;
      clearTimeout(tick);
      clearTimeout(retry);
      pending?.abort();
      channel.disconnect();
      window.removeEventListener('offline', disconnect);
      document.removeEventListener('visibilitychange', display);
    };
  }, [channel, zone, profile, example]);

  return { ...view, failed };
}
