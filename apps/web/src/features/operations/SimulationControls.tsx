import { useTranslation } from '@/i18n/Language';
import React, { useEffect } from 'react';
import {
  Play,
  Pause,
  SkipForward,
  RotateCcw,
  Sliders,
  Flame,
  Search,
  Clock,
  Gauge,
  CheckCircle,
  Zap,
} from 'lucide-react';
import { useOperations } from '../dashboard/OperationsContext';
import { StatusPill } from '../../components/StatusPill';

export type SimulationScenarioId =
  | 'normal_mixed'
  | 'amb_emergency'
  | 'peak_congestion'
  | 'adverse_weather';

export interface SimulationControlsProps {
  onTogglePlay?: (isRunning: boolean) => void;
  onStep?: () => void;
  onReset?: () => void;
  onChangeSpeed?: (speed: number) => void;
  onChangeScenario?: (scenario: SimulationScenarioId) => void;
  onOpenMissionDrawer?: () => void;
  onOpenInspector?: () => void;
  onOpenAuditDrawer?: () => void;
  className?: string;
  style?: React.CSSProperties;
}

export const SimulationControls: React.FC<SimulationControlsProps> = ({
  onTogglePlay,
  onStep,
  onReset,
  onChangeSpeed,
  onChangeScenario,
  onOpenMissionDrawer,
  onOpenInspector,
  onOpenAuditDrawer,
  className = '',
  style,
}) => {
  const tr = useTranslation();
  const {isPlaying:isRunning,playbackSpeed:speedMultiplier,simTimeSec,scenario,blocked}=useOperations();
  const simSeconds=Math.floor(simTimeSec);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.code !== 'Space' || event.repeat || event.defaultPrevented) return;
      if (event.target instanceof Element && event.target.closest('button, input, select, textarea, a, summary, [contenteditable]')) return;
      event.preventDefault();
      onTogglePlay?.(!isRunning);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isRunning, onTogglePlay]);
  const handlePlayToggle = () => {
    const nextState = !isRunning;

    if (onTogglePlay) onTogglePlay(nextState);
  };

  const handleStep = () => {

    if (onStep) onStep();
  };

  const handleReset = () => {

    if (onReset) onReset();
  };

  const handleSpeedChange = (speed: number) => {

    if (onChangeSpeed) onChangeSpeed(speed);
  };

  const handleScenarioChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const newScen = e.target.value as SimulationScenarioId;

    if (onChangeScenario) onChangeScenario(newScen);
  };

  // Format MM:SS
  const mins = Math.floor(simSeconds / 60);
  const secs = simSeconds % 60;
  const timeFormatted = `${mins < 10 ? '0' + mins : mins}:${secs < 10 ? '0' + secs : secs}`;

  return (
    <div
      className={`demo-controls cyber-corner ${className}`}
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '6px 12px',
        backgroundColor: 'rgba(10, 17, 40, 0.92)',
        border: '1px solid #1b2f5b',
        borderRadius: '8px',
        backdropFilter: 'blur(8px)',
        boxShadow: '0 4px 20px rgba(0, 0, 0, 0.5)',
        color: '#f1f5f9',
        fontSize: '0.72rem',
        gap: '10px',
        flexWrap: 'wrap',
        ...style,
      }}
    >
      {/* Left: Playback Controls (Play/Pause, Step, Reset) */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
        <button
          type="button"
          onClick={handlePlayToggle}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
            backgroundColor: isRunning ? 'rgba(239, 71, 111, 0.2)' : 'rgba(6, 214, 160, 0.2)',
            border: `1px solid ${isRunning ? '#ef476f' : '#06d6a0'}`,
            color: isRunning ? 'var(--text-alert)' : '#06d6a0',
            borderRadius: '4px',
            padding: '4px 8px',
            cursor: 'pointer',
            fontWeight: 700,
            fontSize: '0.70rem',
            transition: 'all 0.15s ease',
          }}
          title={isRunning ? tr('Pause Simulation [Space]') : tr('Resume Simulation [Space]')}
        >
          {isRunning ? <Pause size={13} /> : <Play size={13} />}
          <span>{isRunning ? tr('PAUSE') : tr('PLAY')}</span>
        </button>

        <button
          type="button"
          onClick={handleStep}
          disabled={isRunning}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '3px',
            backgroundColor: isRunning ? 'rgba(30, 41, 59, 0.4)' : 'rgba(0, 229, 255, 0.15)',
            border: `1px solid ${isRunning ? '#334155' : '#00e5ff'}`,
            color: isRunning ? 'var(--text-dim)' : '#00e5ff',
            borderRadius: '4px',
            padding: '4px 7px',
            cursor: isRunning ? 'not-allowed' : 'pointer',
            fontSize: '0.68rem',
          }}
          title={tr('Step +1 second (Pause simulation first)')}
        >
          <SkipForward size={12} />
          <span>{tr('Step')}</span>
        </button>

        <button
          type="button"
          onClick={handleReset}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '3px',
            backgroundColor: 'rgba(30, 41, 59, 0.6)',
            border: '1px solid #1e293b',
            color: '#94a3b8',
            borderRadius: '4px',
            padding: '4px 7px',
            cursor: 'pointer',
            fontSize: '0.68rem',
          }}
          title={tr('Reset Simulation Clock to 00:00')}
        >
          <RotateCcw size={12} />
          <span>{tr('Reset')}</span>
        </button>

        {/* Speed multiplier selector */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '2px', marginLeft: '4px' }}>
          {[0.5, 1, 2, 5].map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => handleSpeedChange(s)}
              style={{
                backgroundColor: speedMultiplier === s ? '#00e5ff' : 'rgba(15, 23, 42, 0.6)',
                color: speedMultiplier === s ? '#070d1e' : '#94a3b8',
                border: `1px solid ${speedMultiplier === s ? '#00e5ff' : '#1e293b'}`,
                borderRadius: '3px',
                padding: '2px 5px',
                fontSize: '0.62rem',
                cursor: 'pointer',
                fontWeight: speedMultiplier === s ? 700 : 500,
              }}
            >
              {s}x
            </button>
          ))}
        </div>
      </div>

      {/* Center: Simulation Clock & Scenario Selector */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
        {/* Sim Clock */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '5px',
            backgroundColor: '#070d1e',
            border: '1px solid #1b2f5b',
            padding: '3px 8px',
            borderRadius: '4px',
            fontFamily: 'monospace',
          }}
        >
          <Clock size={12} color="#00e5ff" />
          <span style={{ color: 'var(--text-dim)', fontSize: '0.62rem' }}>{tr('SIM:')}</span>
          <span style={{ color: '#00f5d4', fontWeight: 700, fontSize: '0.78rem' }}>{tr(timeFormatted)}</span>
          <span style={{ color: 'var(--text-dim)', fontSize: '0.58rem' }}>{blocked ? tr('Blocked') : tr('Demo')}</span>
        </div>

        {/* Scenario Selector Dropdown */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <span style={{ fontSize: '0.64rem', color: 'var(--text-dim)' }}>{tr('Scenario:')}</span>
          <select
            aria-label={tr('Scenario:')}
            value={scenario}
            onChange={handleScenarioChange}
            style={{
              backgroundColor: '#070d1e',
              border: '1px solid #1b2f5b',
              color: '#00f5d4',
              borderRadius: '4px',
              padding: '3px 6px',
              fontSize: '0.66rem',
              outline: 'none',
              cursor: 'pointer',
              fontFamily: 'inherit',
            }}
          >
            <option value="amb_emergency">{tr('🚨 AMB-339 Priority Corridor')}</option>
            <option value="normal_mixed">{tr('🚗 Normal mixed demo')}</option>
            <option value="peak_congestion">{tr('⚠️ Peak traffic demo')}</option>
            <option value="adverse_weather">{tr('🌧️ Wet road demo')}</option>
          </select>
        </div>
      </div>

      {/* Right: Operational Modals / Drawers (Mission Control & Unified Inspector & AI Audit) */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
        <button
          type="button"
          onClick={onOpenAuditDrawer}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
            backgroundColor: 'rgba(255, 209, 102, 0.15)',
            border: '1px solid #ffd166',
            color: '#ffd166',
            borderRadius: '4px',
            padding: '4px 8px',
            cursor: 'pointer',
            fontSize: '0.68rem',
            fontWeight: 700,
          }}
          title={tr('Open AI Decision Audit & Explainability Logs')}
        >
          <Zap size={12} />
          <span>{tr('AI Audit')}</span>
        </button>

        <button
          type="button"
          onClick={onOpenMissionDrawer}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
            backgroundColor: 'rgba(239, 71, 111, 0.18)',
            border: '1px solid #ef476f',
            color: 'var(--text-alert)',
            borderRadius: '4px',
            padding: '4px 8px',
            cursor: 'pointer',
            fontSize: '0.68rem',
            fontWeight: 700,
          }}
          title={tr('Open Emergency Vehicle Mission Drawer (AMB-339)')}
        >
          <Flame size={12} className="live-pulse-red" />
          <span>{tr('Mission Control')}</span>
        </button>

        <button
          type="button"
          onClick={onOpenInspector}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
            backgroundColor: 'rgba(0, 229, 255, 0.15)',
            border: '1px solid #00e5ff',
            color: '#00e5ff',
            borderRadius: '4px',
            padding: '4px 8px',
            cursor: 'pointer',
            fontSize: '0.68rem',
            fontWeight: 600,
          }}
          title={tr('Open Unified Object Inspector')}
        >
          <Search size={12} />
          <span>{tr('Inspector')}</span>
        </button>
      </div>
    </div>
  );
};

export default SimulationControls;

