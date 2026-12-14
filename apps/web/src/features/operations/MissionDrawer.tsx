import { useTranslation } from '@/i18n/Language';
import React from 'react';
import { Flame, X, AlertTriangle, Hospital } from 'lucide-react';
import { CORRIDOR_NODES } from '../corridor/CorridorRouteMap2D';
import { useOperations } from '../dashboard/OperationsContext';
import { StatusPill } from '../../components/StatusPill';
import { EmergencyMission, DataProvenance } from '@clearway/shared';

export interface MissionDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onTogglePreemption?: (active: boolean) => void;
}

export const MissionDrawer: React.FC<MissionDrawerProps> = ({
  isOpen,
  onClose,
  onTogglePreemption,
}) => {
  const tr = useTranslation();
  const {priority,trip,blocked:simulatedObstacle,setBlocked:setSimulatedObstacle}=useOperations();
  const missionStatus=priority?(trip.progress>=1?'COMPLETED':'ACTIVE'):'STANDBY';
  const etaSeconds=Math.ceil(trip.eta??0);
  const speedKmh=Math.round(trip.speed*3.6);
  if (!isOpen) return null;

  const missionData: EmergencyMission = {
    mission_id: 'EM-2026-088',
    vehicle_id: 'AMB-339',
    vehicle_type: 'ambulance',
    target_facility: 'Metropolitan General Hospital (Trauma Center)',
    eta_hospital_min: Number((etaSeconds / 60).toFixed(1)),
    status: missionStatus,
    corridor_intersections: ['INT-0455', 'INT-0456', 'INT-0457', 'INT-0458'],
    provenance: 'DEMO_FIXTURE' as DataProvenance,
  };

  const handleToggleActive = () => {
    const nextStatus = priority ? 'STANDBY' : 'ACTIVE';

    if (onTogglePreemption) {
      onTogglePreemption(nextStatus === 'ACTIVE');
    }
  };

  return (
    <div
      style={{
        position: 'fixed', maxWidth:'100vw',
        top: '48px',
        right: '0',
        width: '380px',
        height: 'calc(100vh - 48px)',
        backgroundColor: '#0a1428',
        borderLeft: '1px solid #1b2f5b',
        boxShadow: '-8px 0 30px rgba(0, 0, 0, 0.7)',
        zIndex: 100,
        display: 'flex',
        flexDirection: 'column',
        boxSizing: 'border-box',
        overflowY: 'auto',
      }}
    >
      {/* Drawer Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '12px 16px',
          borderBottom: '1px solid #1b2f5b',
          backgroundColor: '#070d1e',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <div
            style={{
              width: '28px',
              height: '28px',
              borderRadius: '6px',
              backgroundColor: 'rgba(239, 71, 111, 0.2)',
              border: '1px solid #ef476f',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Flame size={16} color="#ef476f" className="live-pulse-red" />
          </div>
          <div>
            <div style={{ fontSize: '0.85rem', fontWeight: 800, color: '#f1f5f9' }}>
              {tr('Mission Control:')} {missionData.mission_id}
            </div>
            <div style={{ fontSize: '0.62rem', color: '#94a3b8' }}>
              {tr('Priority Vehicle Emergency Corridor')}
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          style={{
            background: 'none',
            border: 'none',
            color: '#94a3b8',
            cursor: 'pointer',
            padding: '4px',
            borderRadius: '4px',
          }}
          title={tr('Close Mission Drawer [ESC]')}
        >
          <X size={18} />
        </button>
      </div>

      {/* Body Content */}
      <div style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
        {/* Mission Status Card */}
        <div
          style={{
            backgroundColor: '#0d1b38',
            border: '1px solid #1b2f5b',
            borderRadius: '6px',
            padding: '10px 12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
            <span style={{ fontSize: '0.68rem', color: '#94a3b8' }}>{tr('Corridor Pre-emption Status')}</span>
            <StatusPill
              label={simulatedObstacle ? 'BLOCKED' : missionStatus === 'ACTIVE' ? 'CORRIDOR ACTIVE' : missionStatus}
              variant={missionStatus === 'ACTIVE' ? 'red' : 'neutral'}
              size="xs"
              pulse={missionStatus === 'ACTIVE'}
            />
          </div>

          {/* Large ETA and Speed Readout */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', textAlign: 'center' }}>
            <div style={{ backgroundColor: '#070d1e', padding: '8px', borderRadius: '4px', border: '1px solid #162547' }}>
              <div style={{ fontSize: '0.62rem', color: '#64748b' }}>{tr('Time to Hospital')}</div>
              <div style={{ fontSize: '1.2rem', fontWeight: 800, color: '#00f5d4', fontFamily: 'monospace' }}>
                {trip.eta==null?tr('Unknown'):etaSeconds+'s'}
              </div>
              <div style={{ fontSize: '0.58rem', color: '#06d6a0' }}>{tr('1.8 km Remaining')}</div>
            </div>

            <div style={{ backgroundColor: '#070d1e', padding: '8px', borderRadius: '4px', border: '1px solid #162547' }}>
              <div style={{ fontSize: '0.62rem', color: '#64748b' }}>{tr('Vehicle Speed')}</div>
              <div style={{ fontSize: '1.2rem', fontWeight: 800, color: '#ef476f', fontFamily: 'monospace' }}>
                {speedKmh} <span style={{ fontSize: '0.65rem' }}>km/h</span>
              </div>
              <div style={{ fontSize: '0.58rem', color: '#94a3b8' }}>{tr('Unit:')} {missionData.vehicle_id}</div>
            </div>
          </div>
        </div>

        {/* Target Facility & Vehicle Profile */}
        <div
          style={{
            backgroundColor: '#0d1b38',
            border: '1px solid #1b2f5b',
            borderRadius: '6px',
            padding: '10px 12px',
            fontSize: '0.68rem',
            color: '#cbd5e1',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '6px' }}>
            <Hospital size={14} color="#00e5ff" />
            <strong style={{ color: '#f1f5f9' }}>{tr('Destination Facility')}</strong>
          </div>
          <div style={{ color: '#00f5d4', fontWeight: 600, marginBottom: '6px' }}>
            {tr(missionData.target_facility)}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '4px', fontSize: '0.62rem', color: '#94a3b8' }}>
            <div>{tr('Unit Type:')} <strong style={{ color: '#f1f5f9' }}>{tr('ALS Ambulance')}</strong></div>
            <div>{tr('Call Sign:')} <strong style={{ color: '#f1f5f9' }}>AMB-339</strong></div>
            <div>{tr('Corridor:')} <strong style={{ color: '#00e5ff' }}>{tr('5th Avenue E-W')}</strong></div>
            <div>{tr('Dispatched:')} <strong style={{ color: '#f1f5f9' }}>{tr('Station 04 (02m 14s)')}</strong></div>
          </div>
        </div>

        {/* 4-Intersection Node Chain State Machine */}
        <div
          style={{
            backgroundColor: '#0d1b38',
            border: '1px solid #1b2f5b',
            borderRadius: '6px',
            padding: '10px 12px',
          }}
        >
          <div style={{ fontSize: '0.68rem', fontWeight: 700, color: '#94a3b8', marginBottom: '8px' }}>
            {tr('Corridor Nodes Green Wave Chain')}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            {CORRIDOR_NODES.map(({id,label,crossStreet,distanceM}) => {
              const remaining = distanceM - trip.x;
              const cleared = priority && remaining < 0;
              const state = !priority ? 'STANDBY' : cleared ? 'CLEARED' : simulatedObstacle ? 'BLOCKED'
                : 'ETA ' + Math.ceil(remaining / trip.speed) + ' s';
              return <div key={id} style={{display:'flex',justifyContent:'space-between',fontSize:'0.7rem'}}>
                <span>{tr(label)} / {crossStreet}</span>
                <strong style={{color:cleared?'#06d6a0':'#00e5ff'}}>{tr(state)}</strong>
              </div>;
            })}
          </div>
        </div>

        {/* Operational Actions */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <button
            type="button"
            onClick={handleToggleActive}
            style={{
              padding: '8px',
              backgroundColor: missionStatus === 'ACTIVE' ? 'rgba(239, 71, 111, 0.25)' : 'rgba(6, 214, 160, 0.25)',
              border: `1px solid ${missionStatus === 'ACTIVE' ? '#ef476f' : '#06d6a0'}`,
              color: missionStatus === 'ACTIVE' ? '#ef476f' : '#06d6a0',
              borderRadius: '5px',
              fontSize: '0.72rem',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            {priority ? tr('DISENGAGE CORRIDOR PRE-EMPTION') : tr('ENGAGE CORRIDOR PRE-EMPTION')}
          </button>

          <button
            type="button"
            onClick={() => setSimulatedObstacle(!simulatedObstacle)}
            style={{
              padding: '6px',
              backgroundColor: simulatedObstacle ? 'rgba(255, 209, 102, 0.2)' : 'rgba(30, 41, 59, 0.6)',
              border: `1px solid ${simulatedObstacle ? '#ffd166' : '#1e293b'}`,
              color: simulatedObstacle ? '#ffd166' : '#94a3b8',
              borderRadius: '5px',
              fontSize: '0.68rem',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '4px',
            }}
          >
            <AlertTriangle size={12} />
            <span>{simulatedObstacle ? tr('Remove Spillback Obstacle') : tr('Inject Simulated Spillback (INC-092)')}</span>
          </button>
        </div>

        {/* Simulated Obstacle Notice */}
        {simulatedObstacle && (
          <div
            style={{
              padding: '6px 8px',
              backgroundColor: 'rgba(255, 209, 102, 0.12)',
              border: '1px solid rgba(255, 209, 102, 0.35)',
              borderRadius: '4px',
              fontSize: '0.62rem',
              color: '#ffd166',
            }}
          >
            <strong>{tr('Incident Active:')}</strong> {tr('Stalled delivery truck on 5th Ave EB lane 2. AI route advisor recommendation: dynamic green wave extension on Oak St.')}
          </div>
        )}

        {/* Safety Gate & Provenance Disclaimer */}
        <div
          style={{
            marginTop: 'auto',
            padding: '8px',
            backgroundColor: '#070d1e',
            borderRadius: '4px',
            border: '1px dashed #1b2f5b',
            fontSize: '0.60rem',
            color: '#64748b',
          }}
        >
          <div style={{ color: '#00f5d4', fontWeight: 600, marginBottom: '2px' }}>
            {tr('SAFETY INTERLOCK ACTIVE — DEMO_FIXTURE')}
          </div>
          <div>
            {tr('All corridor signal timing adjustments are computed in software simulation mode. No direct physical actuator commands are permitted on live public roadways.')}
          </div>
        </div>
      </div>
    </div>
  );
};

export default MissionDrawer;

