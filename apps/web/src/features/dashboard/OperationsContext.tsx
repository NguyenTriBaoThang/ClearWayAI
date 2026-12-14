import { readPreference } from '@/services/preferences';
/**
 * Operations Center Real-Time Context & State Manager
 *
 * Coordinates live telemetry, backend API integration, WebSocket streaming,
 * simulation execution, emergency mission pre-clearance, and safety audit feeds.
 */

import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import {
  ConnectionStatus,
  MissionItem,
  MultiNodeETAReport,
  CorridorPlanResult,
  SafetyAuditResult,
  SnapshotSummary,
} from '../../types';
import { demoTrip, DemoScenario } from './demoTrip';
import * as api from '../../services/api';
import { useWebSocketStream } from '../../services/websocket';

interface OperationsContextType {
  // Connection & System
  connectionStatus: ConnectionStatus;
  latencyMs: number;
  fps: number;
  simulationId: string;
  scenario: DemoScenario;
  setScenario: (scenario: DemoScenario) => void;
  reset: () => void;
  priority: boolean;
  setPriority: (enabled: boolean) => void;
  blocked: boolean;
  setBlocked: (blocked: boolean) => void;
  trip: ReturnType<typeof demoTrip>;
  simTimeSec: number;
  isPlaying: boolean;
  playbackSpeed: number;

  // Corridor & Mission Telemetry
  activeMission: MissionItem | null;
  multiNodeETA: MultiNodeETAReport | null;
  corridorPlan: CorridorPlanResult | null;
  safetyAudit: SafetyAuditResult | null;
  snapshots: SnapshotSummary[];
  latestSnapshot: any | null;

  // Operational Actions
  togglePlay: () => void;
  stepSimulation: (dt?: number) => Promise<void>;
  setPlaybackSpeed: (speed: number) => void;
  dispatchMission: (vehicleId?: string) => Promise<void>;
  evaluateNodePreclearance: (nodeId: string) => Promise<void>;
  refreshCorridorState: () => Promise<void>;
}

const OperationsContext = createContext<OperationsContextType | null>(null);

export const OperationsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const simulationId = 'sim-corridor-oak';
  const [simTimeSec, setSimTimeSec] = useState(9);
  const [isPlaying, setIsPlaying] = useState(true);
  const [playbackSpeed, setPlaybackSpeed] = useState(() => {
    const saved = Number(readPreference('clearway.speed'));
    return [0.5, 1, 2, 5].includes(saved) ? saved : 1;
  });
  const [scenario, changeScenario] = useState<DemoScenario>('amb_emergency');
  const [priority, setPriority] = useState(true);
  const [blocked, setBlocked] = useState(false);
  const [activeMission, setActiveMission] = useState<MissionItem | null>(null);
  const [multiNodeETA, setMultiNodeETA] = useState<MultiNodeETAReport | null>(null);
  const trip = demoTrip(simTimeSec, scenario, priority, blocked);
  const reset = () => {
    setSimTimeSec(0);
    setIsPlaying(false);
    setBlocked(false);
  };
  const setScenario = (next: DemoScenario) => {
    changeScenario(next);
    setSimTimeSec(0);
    setPriority(next !== 'normal_mixed');
    setBlocked(false);
  };
  const [corridorPlan, setCorridorPlan] = useState<CorridorPlanResult | null>(null);
  const [safetyAudit, setSafetyAudit] = useState<SafetyAuditResult | null>(null);
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([]);
  const [latestSnapshot, setLatestSnapshot] = useState<any | null>(null);

  // Real-time WebSocket hook
  const { status, latencyMs, fps } = useWebSocketStream({
    simulationId,
    onSnapshot: (snapData) => {
      setLatestSnapshot(snapData);
    },
    onEvent: (event, payload) => {
      console.log(`[WebSocket Event] ${event}:`, payload);
    },
  });

  // Initial data loading from REST API
  const refreshCorridorState = useCallback(async () => {
    try {
      const [plan, audit, missionsList] = await Promise.all([
        api.getCorridorPlan(),
        api.getSafetyAudit(),
        api.listMissions(),
      ]);

      setCorridorPlan(plan);
      setSafetyAudit(audit);

      const primary = missionsList.find((m) => m.is_active);
      setActiveMission(primary ?? null);
      setMultiNodeETA(primary ? await api.getMissionETA(primary.mission_id) : null);
    } catch (err) {
      console.warn('Could not refresh corridor state from API:', err);
    }
  }, []);

  useEffect(() => {
    refreshCorridorState();
  }, [refreshCorridorState]);

  // The dashboard demonstrates a local fixture. Server episodes have their own clock.
  useEffect(() => {
    if (!isPlaying || blocked) return;
    const timer = setInterval(
      () => setSimTimeSec((t) => Math.round((t + 0.1 * playbackSpeed) * 100) / 100),
      100,
    );
    return () => clearInterval(timer);
  }, [isPlaying, playbackSpeed, blocked]);
  const togglePlay = useCallback(() => setIsPlaying((value) => !value), []);
  const stepSimulation = async (dt = 1) => {
    setIsPlaying(false);
    if (!blocked) setSimTimeSec((t) => t + dt);
  };

  const dispatchMission = useCallback(async (vehicleId = 'AMB-339') => {
    try {
      const newMission = await api.createMission(vehicleId, 1);
      setActiveMission(newMission);
      const eta = await api.getMissionETA(newMission.mission_id);
      setMultiNodeETA(eta);
    } catch (err) {
      console.warn('Failed to dispatch mission:', err);
    }
  }, []);

  const evaluateNodePreclearance = useCallback(async (nodeId: string) => {
    try {
      const decision = await api.evaluatePreclearance(nodeId);
      console.log(`Pre-clearance decision for ${nodeId}:`, decision);
    } catch (err) {
      console.warn('Failed to evaluate preclearance:', err);
    }
  }, []);

  return (
    <OperationsContext.Provider
      value={{
        connectionStatus: status,
        latencyMs,
        fps,
        simulationId,
        scenario,
        setScenario,
        reset,
        priority,
        setPriority,
        blocked,
        setBlocked,
        trip,
        simTimeSec,
        isPlaying,
        playbackSpeed,
        activeMission,
        multiNodeETA,
        corridorPlan,
        safetyAudit,
        snapshots,
        latestSnapshot,
        togglePlay,
        stepSimulation,
        setPlaybackSpeed,
        dispatchMission,
        evaluateNodePreclearance,
        refreshCorridorState,
      }}
    >
      {children}
    </OperationsContext.Provider>
  );
};

export const useOperations = (): OperationsContextType => {
  const context = useContext(OperationsContext);
  if (!context) {
    throw new Error('useOperations must be used within an OperationsProvider');
  }
  return context;
};

export const useSafeOperations = (): OperationsContextType | null => {
  return useContext(OperationsContext);
};
