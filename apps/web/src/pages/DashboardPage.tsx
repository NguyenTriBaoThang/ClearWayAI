import { readPreference } from '@/services/preferences';
import { useTranslation } from '@/i18n/Language';
import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { StreamStatus } from '../layout/TopBar';
import { CameraSources } from '../features/dashboard/CameraSources';
import { V2XHardwareCard } from '../features/operations/V2XHardwareCard';
import { PhaseTimingCard } from '../features/operations/PhaseTimingCard';
import { AdaptiveSignalCard } from '../features/operations/AdaptiveSignalCard';
import { IoTSensorsCard } from '../features/operations/IoTSensorsCard';
import { AnalyticsCard } from '../features/operations/AnalyticsCard';
import { DigitalTwinCanvas } from '../features/digital-twin/DigitalTwinCanvas';
import { SimulationControls } from '../features/operations/SimulationControls';
import { MissionDrawer } from '../features/operations/MissionDrawer';
import { UnifiedInspector } from '../features/operations/UnifiedInspector';
import { DecisionAuditDrawer } from '../features/operations/DecisionAuditDrawer';
import { CorridorOperationsView } from '../features/corridor/CorridorOperationsView';
import { OperationsProvider, useOperations } from '../features/dashboard/OperationsContext';

const DashboardContent: React.FC = () => {
  const tr = useTranslation();
  const [isMissionDrawerOpen, setIsMissionDrawerOpen] = useState<boolean>(false);
  const [isInspectorOpen, setIsInspectorOpen] = useState<boolean>(false);
  const [isAuditDrawerOpen, setIsAuditDrawerOpen] = useState<boolean>(false);
  const [viewportMode, setViewportMode] = useState<'3D' | 'CORRIDOR_2D'>(() =>
    readPreference('clearway.view') === 'CORRIDOR_2D' ? 'CORRIDOR_2D' : '3D',
  );
  const operations = useOperations();
  React.useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsMissionDrawerOpen(false);
        setIsInspectorOpen(false);
        setIsAuditDrawerOpen(false);
      }
    };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, []);
  const [focus, setFocus] = useState<{ id: string; type: string }>();
  const track = (id: string, type: string) => {
    setIsInspectorOpen(false);
    setViewportMode('3D');
    setFocus({ id, type });
  };

  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
        padding: '8px',
        minHeight: 'calc(100vh - 48px)',
        boxSizing: 'border-box',
        backgroundColor: '#070d1e',
        position: 'relative',
      }}
    >
      {/* Top 3 Panels Row: 1.25fr 1fr 1.35fr */}
      <div className="dashboard-grid-top">
        <V2XHardwareCard />
        <PhaseTimingCard />
        <AdaptiveSignalCard />
      </div>

      {/* Center Viewport Switcher & Primary Display */}
      <div
        style={{
          flex: '1 1 auto',
          minHeight: '440px',
          display: 'flex',
          flexDirection: 'column',
          position: 'relative',
        }}
      >
        <div className="dashboard-tabs">
          <span>
            {tr('Demo fixture ·')} {tr(operations.scenario.replace(/_/g, ' '))} ·{' '}
            {operations.blocked ? tr('Blocked') : operations.priority ? tr('Priority') : tr('Normal')}
          </span>
          <StreamStatus />
          <Link to="/dispatch" style={{color:'#61dff8',fontSize:12,padding:'4px 8px'}}>{tr('Dispatch center ↗')}</Link>
          <button
            onClick={() => setViewportMode('3D')}
            style={{
              padding: '4px 10px',
              fontSize: '0.68rem',
              fontWeight: 700,
              borderRadius: '4px',
              cursor: 'pointer',
              border: viewportMode === '3D' ? '1px solid #00e5ff' : '1px solid transparent',
              backgroundColor: viewportMode === '3D' ? '#1b2f5b' : 'transparent',
              color: viewportMode === '3D' ? '#00e5ff' : '#94a3b8',
            }}
          >
            {tr('3D DIGITAL TWIN')}
          </button>
          <button
            onClick={() => setViewportMode('CORRIDOR_2D')}
            style={{
              padding: '4px 10px',
              fontSize: '0.68rem',
              fontWeight: 700,
              borderRadius: '4px',
              cursor: 'pointer',
              border: viewportMode === 'CORRIDOR_2D' ? '1px solid #06d6a0' : '1px solid transparent',
              backgroundColor: viewportMode === 'CORRIDOR_2D' ? '#1b2f5b' : 'transparent',
              color: viewportMode === 'CORRIDOR_2D' ? '#06d6a0' : '#94a3b8',
            }}
          >
            {tr('2D CORRIDOR MAP & TIMELINE')}
          </button>
        </div>

        {viewportMode === '3D' ? (
          <DigitalTwinCanvas intersectionId="INT-0457" focus={focus} />
        ) : (
          <div style={{ flex: 1, minWidth: 0, overflowX: 'auto' }}>
            <CorridorOperationsView />
          </div>
        )}

        <div className="dashboard-toolbar">
          <SimulationControls
            onTogglePlay={operations.togglePlay}
            onStep={() => operations.stepSimulation(1)}
            onReset={operations.reset}
            onChangeScenario={operations.setScenario}
            onChangeSpeed={operations.setPlaybackSpeed}
            onOpenMissionDrawer={() => setIsMissionDrawerOpen(true)}
            onOpenInspector={() => setIsInspectorOpen(true)}
            onOpenAuditDrawer={() => setIsAuditDrawerOpen(true)}
          />
        </div>
      </div>

      {/* Bottom 2 Panels Row: 1.2fr 1.3fr */}
      <div className="dashboard-grid-bottom" id="alerts">
        <IoTSensorsCard />
        <AnalyticsCard />
      </div>

      {/* Interactive Operational Drawers */}
      <CameraSources />
      <MissionDrawer
        onTogglePreemption={operations.setPriority}
        isOpen={isMissionDrawerOpen}
        onClose={() => setIsMissionDrawerOpen(false)}
      />

      <UnifiedInspector
        onTrackEntity={track}
        isOpen={isInspectorOpen}
        onClose={() => setIsInspectorOpen(false)}
      />

      <DecisionAuditDrawer isOpen={isAuditDrawerOpen} onClose={() => setIsAuditDrawerOpen(false)} />
    </div>
  );
};

export const DashboardPage: React.FC = () => {
  return (
    <OperationsProvider>
      <DashboardContent />
    </OperationsProvider>
  );
};

export default DashboardPage;
