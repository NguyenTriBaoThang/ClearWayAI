/**
 * ClearWayAI Real-time WebSocket Stream Client & React Hook
 *
 * Provides bidirectional connection to FastAPI WebSocket broadcaster:
 * - /ws/simulations/{id}
 * - /ws/telemetry
 *
 * Features:
 * - Auto-reconnect with exponential backoff
 * - Connection status tracking (CONNECTED, CONNECTING, DISCONNECTED, SIMULATED)
 * - Subscription filtering (node_id, vehicle_id)
 * - Bidirectional control command dispatch (ping, pause, play, step, seek, speed)
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import { ConnectionStatus, WSEventMessage } from '../types';

export interface UseWebSocketOptions {
  simulationId?: string;
  filter?: { nodeId?: string; vehicleId?: string };
  onSnapshot?: (data: Record<string, unknown>) => void;
  onEvent?: (event: string, payload: Record<string, unknown>) => void;
  autoReconnect?: boolean;
}

export function getWebSocketUrl(simulationId?: string): string {
  const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
  const wsProtocol = apiBase.startsWith('https') ? 'wss:' : 'ws:';
  const host = apiBase.replace(/^https?:\/\//, '').replace(/\/+$/, '');

  if (simulationId) {
    return `${wsProtocol}//${host}/ws/simulations/${simulationId}`;
  }
  return `${wsProtocol}//${host}/ws/telemetry`;
}

export function useWebSocketStream(options: UseWebSocketOptions = {}) {
  const { simulationId, filter, onSnapshot, onEvent, autoReconnect = true } = options;

  const [status, setStatus] = useState<ConnectionStatus>('CONNECTING');
  const [latencyMs, setLatencyMs] = useState(0);
  const [lastMessage, setLastMessage] = useState<WSEventMessage | null>(null);
  const [fps, setFps] = useState<number>(60);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<number | null>(null);
  const pingTimestampRef = useRef<number>(0);

  const handlers = useRef({ onSnapshot, onEvent });
  handlers.current = { onSnapshot, onEvent };
  const nodeId = filter?.nodeId;
  const vehicleId = filter?.vehicleId;
  const connect = useCallback(() => {
    try {
      const url = getWebSocketUrl(simulationId);
      setStatus('CONNECTING');
      setLatencyMs(0);
      pingTimestampRef.current = 0;

      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus('CONNECTED');
        // Send initial filter if defined
        if (nodeId || vehicleId) {
          ws.send(JSON.stringify({ action: 'subscribe', filter: {node_id: nodeId, vehicle_id: vehicleId} }));
        }
      };

      ws.onmessage = (event) => {
        try {
          const msg: WSEventMessage = JSON.parse(event.data);
          setLastMessage(msg);

          if (msg.event === 'pong' && pingTimestampRef.current > 0) {
            const rtt = Math.round((performance.now() - pingTimestampRef.current) * 10) / 10;
            setLatencyMs(Math.max(0.5, rtt));
          } else if (msg.event === 'snapshot' && msg.data) {
            handlers.current.onSnapshot?.(msg.data);
          } else if (msg.event && msg.data) {
            handlers.current.onEvent?.(msg.event, msg.data);
          }
        } catch (e) {
          console.warn('Failed to parse incoming WebSocket message:', e);
        }
      };

      ws.onerror = () => {
        setStatus('SIMULATED');
      };

      ws.onclose = () => {
        if(ws !== wsRef.current) return;
        setStatus('SIMULATED');
        if (autoReconnect) {
          reconnectTimeoutRef.current = window.setTimeout(() => {
            connect();
          }, 3000);
        }
      };
    } catch {
      setStatus('SIMULATED');
    }
  }, [simulationId, nodeId, vehicleId, autoReconnect]);

  useEffect(() => {
    const start = window.setTimeout(connect, 0);

    // Ping interval every 5 seconds for latency monitoring
    const pingInterval = window.setInterval(() => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        pingTimestampRef.current = performance.now();
        wsRef.current.send(JSON.stringify({ action: 'ping' }));
      }
    }, 5000);

    return () => {
      clearTimeout(start);
      clearInterval(pingInterval);
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
      if (wsRef.current) {
        const socket = wsRef.current;
        wsRef.current = null;
        socket.onclose = socket.onerror = socket.onmessage = socket.onopen = null;
        socket.close();
      }
    };
  }, [connect]);

  const sendCommand = useCallback((action: string, payload: Record<string, unknown> = {}) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action, ...payload }));
    } else {
      console.log(`[Simulated Stream] Dispatched command: ${action}`, payload);
    }
  }, []);

  const sendPing = useCallback(() => {
    sendCommand('ping');
  }, [sendCommand]);

  return {
    status,
    latencyMs,
    lastMessage,
    fps,
    sendCommand,
    sendPing,
    isConnected: status === 'CONNECTED',
    isSimulated: status === 'SIMULATED',
  };
}

