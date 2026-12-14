import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../../services/api';
import { validPacket, type Packet, type Snapshot } from './protocol';

export const base = '/api/v2/dispatch/console';
const encode = new TextEncoder();
const hex = (bytes: ArrayBuffer) =>
  Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, '0')).join('');

export async function operatorKey(secret: string) {
  if (!crypto.subtle) throw Error('Operator signing requires localhost or HTTPS.');
  if (encode.encode(secret).length < 32)
    throw Error('Enter the demo operator key configured on the API host (32 bytes minimum).');
  return crypto.subtle.importKey('raw', encode.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, [
    'sign',
  ]);
}

async function proof(
  key: CryptoKey,
  instance: string,
  method: string,
  path: string,
  body = '',
  idempotency = '',
) {
  const stamp = String(Math.floor(Date.now() / 1000));
  const nonce = hex(crypto.getRandomValues(new Uint8Array(16)).buffer);
  const hash = hex(await crypto.subtle.digest('SHA-256', encode.encode(body)));
  const msg = JSON.stringify([instance, method, path, hash, stamp, nonce, idempotency]);
  const mac = hex(await crypto.subtle.sign('HMAC', key, encode.encode(msg)));
  return { 'x-dispatch-time': stamp, 'x-dispatch-nonce': nonce, 'x-dispatch-signature': mac };
}
export async function signed(
  key: CryptoKey,
  instance: string,
  suffix: string,
  payload?: object,
  idempotency = '',
): Promise<Snapshot> {
  return signedDispatch<Snapshot>(key, instance, '/missions' + suffix, payload, idempotency);
}

export async function signedDispatch<T>(
  key: CryptoKey,
  instance: string,
  suffix: string,
  payload?: object,
  idempotency = '',
): Promise<T> {
  const path = base + suffix;
  const method = payload ? 'POST' : 'GET';
  const body = payload ? JSON.stringify({ ...payload, mode: 'SIMULATION' }) : '';
  const auth = await proof(key, instance, method, path, body, idempotency);
  const response = await fetch(API_BASE_URL + path, {
    method,
    cache: 'no-store',
    signal: AbortSignal.timeout(suffix.startsWith('/arbitration/') ? 35000 : 15000),
    headers: {
      ...auth,
      'Content-Type': 'application/json',
      ...(idempotency ? { 'Idempotency-Key': idempotency } : {}),
    },
    body: body || undefined,
  });
  const data = await response.json();
  if (!response.ok)
    throw Error(
      typeof data.detail === 'string' ? data.detail : 'Command rejected (HTTP ' + response.status + ')',
    );
  return data;
}

export function useDispatchStream(
  id: string | undefined,
  key: CryptoKey | null,
  instance: string,
  accept: (s: Snapshot) => void,
) {
  const [stream, set] = useState({ status: 'Idle', sequence: 0 });
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (!id || !key) {
      set({ status: 'Idle', sequence: 0 });
      return;
    }
    let active = true,
      timer = 0,
      watchdog = 0;
    let socket: WebSocket | undefined;
    const stale = () => {
      if (!active) return;
      clearTimeout(watchdog);
      clearTimeout(timer);
      if (socket) {
        socket.onclose = null;
        socket.onmessage = null;
        socket.close();
      }
      set({ status: 'Stale', sequence: 0 });
      timer = window.setTimeout(connect, 2000);
    };
    async function connect() {
      if (!key || !id || !active) return;
      let seq = 0;
      try {
        const path = '/ws/v2/dispatch/' + encodeURIComponent(id);
        const auth = await proof(key, instance, 'WS', path);
        if (!active) return;
        const ws = new WebSocket(API_BASE_URL.replace(/^http/, 'ws') + path);
        socket = ws;
        ws.onopen = () => ws.send(JSON.stringify(auth));
        watchdog = window.setTimeout(stale, 5500);
        ws.onclose = (e) => {
          if (!active) return;
          if ([4403, 4404].includes(e.code)) {
            clearTimeout(watchdog);
            set({ status: 'Denied', sequence: 0 });
            return;
          }
          stale();
        };
        ws.onmessage = ({ data }) => {
          if (!active || socket !== ws) return;
          try {
            const packet: Packet = JSON.parse(data);
            if (!validPacket(packet, seq, id)) return stale();
            clearTimeout(watchdog);
            watchdog = window.setTimeout(stale, 4000);
            seq = packet.sequence;
            accept(packet.data);
            set({ status: 'Live', sequence: seq });
          } catch {
            stale();
          }
        };
      } catch {
        stale();
      }
    }
    set({ status: 'Syncing', sequence: 0 });
    void connect();
    return () => {
      active = false;
      clearTimeout(timer);
      clearTimeout(watchdog);
      if (socket) {
        socket.onopen = socket.onmessage = socket.onclose = null;
        socket.close();
      }
    };
  }, [id, key, instance, accept, attempt]);
  return { ...stream, reconnect: () => retry((n) => n + 1) };
}
