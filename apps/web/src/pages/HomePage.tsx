import { useTranslation } from '@/i18n/Language';
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Box, LayoutDashboard, Cpu, ShieldCheck, Activity, ArrowRight, Database } from 'lucide-react';
import { fetchSystemStatus } from '../services/api';
import { SystemStatus } from '../types';

export const HomePage: React.FC = () => {
  const tr = useTranslation();
  const [status, setStatus] = useState<SystemStatus | null>(null);

  useEffect(() => {
    let active=true;
    const refresh=()=>fetchSystemStatus().then(data=>{if(active)setStatus(data);}).catch(()=>{if(active)setStatus(null);});
    void refresh();
    const timer=setInterval(refresh,15000);
    return ()=>{active=false;clearInterval(timer);};
  }, []);

  return (
    <div className="home-page" style={{ padding: '24px 32px', maxWidth: '1200px', margin: '0 auto' }}>
      {/* Welcome Banner */}
      <div
        style={{
          background: 'linear-gradient(135deg, #0d1b38 0%, #070d1e 100%)',
          border: '1px solid #1b2f5b',
          borderRadius: '12px',
          padding: '28px',
          marginBottom: '24px',
          boxShadow: '0 8px 32px rgba(0,0,0,0.4)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
          <Activity size={22} color="#00f5d4" />
          <h1 style={{ fontSize: '1.6rem', fontWeight: 800, color: '#f8fafc', letterSpacing: '0.02em' }}>
            ClearWay AI
          </h1>
          <span
            style={{
              backgroundColor: 'rgba(0, 229, 255, 0.15)',
              color: '#00e5ff',
              fontSize: '0.72rem',
              fontWeight: 700,
              padding: '2px 8px',
              borderRadius: '12px',
              border: '1px solid rgba(0, 229, 255, 0.3)',
            }}
          >
            v0.1.0-alpha
          </span>
        </div>

        <p style={{ color: '#94a3b8', fontSize: '0.95rem', maxWidth: '800px', lineHeight: 1.6, marginBottom: '20px' }}>
          {tr('A high-fidelity 3D Digital Twin, Multi-Intersection Adaptive Signal Coordination, and Emergency Vehicle Pre-clearance platform. Explore recorded SUMO traffic in 3D or try local scenarios on the dashboard.')}
        </p>

        {/* Safety & Provenance Box */}
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '12px',
            background: 'rgba(11, 21, 45, 0.7)',
            padding: '12px 16px',
            borderRadius: '8px',
            border: '1px solid #1e3a8a',
            fontSize: '0.8rem',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <ShieldCheck size={16} color="#06d6a0" />
            <span style={{ color: '#94a3b8' }}>{tr('Safety Gate:')}</span>
            <strong style={{ color: '#06d6a0' }}>{tr(status?.mode || 'Unconfirmed')}</strong>
          </div>
          <div style={{ color: '#334155' }}>|</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <Database size={16} color="#ffd166" />
            <span style={{ color: '#94a3b8' }}>{tr('Data Provenance:')}</span>
            <strong style={{ color: '#ffd166' }}>{tr(status?.data_provenance || 'Local preview')}</strong>
          </div>
          <div style={{ color: '#334155' }}>|</div>
          <div style={{ color: '#cbd5e1' }}>
            {tr('Public Signal Override:')} <strong style={{ color: '#ef476f' }}>{tr('STRICTLY DISABLED')}</strong>
          </div>
        </div>
      </div>

      <div className="work-actions">
        <span>{status ? tr('API ')+tr(status.status) : tr('Waiting for API connection')}</span>
        <a href="/demo/index.html">{tr('Offline demo · B2 vs V2')}</a>
        <Link to="/advisories">{tr('Area advisories')}</Link>
        <Link to="/cameras">{tr('Camera wall')}</Link>
        <Link to="/experiments">{tr('Experiments')}</Link><Link to="/settings">{tr('Settings and diagnostics')}</Link>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%,280px), 1fr))', gap: '16px' }}>
        <Link
          to="/dashboard"
          style={{
            backgroundColor: '#0d1b38',
            border: '1px solid #1b2f5b',
            borderRadius: '8px',
            padding: '20px',
            textDecoration: 'none',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            transition: 'border-color 0.2s',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '10px' }}>
              <LayoutDashboard size={20} color="#00e5ff" />
              <h3 style={{ fontSize: '1.05rem', fontWeight: 600, color: '#f8fafc' }}>{tr('Operations Dashboard')}</h3>
            </div>
            <p style={{ color: '#94a3b8', fontSize: '0.82rem', lineHeight: 1.5 }}>
              {tr('Explore simulated V2X telemetry, signal timing and queue estimates alongside a 3D corridor.')}
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#00e5ff', fontSize: '0.8rem', fontWeight: 600, marginTop: '16px' }}>
            {tr('Open Dashboard')} <ArrowRight size={14} />
          </div>
        </Link>

        <Link
          to="/digital-twin"
          style={{
            backgroundColor: '#0d1b38',
            border: '1px solid #1b2f5b',
            borderRadius: '8px',
            padding: '20px',
            textDecoration: 'none',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '10px' }}>
              <Box size={20} color="#00f5d4" />
              <h3 style={{ fontSize: '1.05rem', fontWeight: 600, color: '#f8fafc' }}>{tr('3D Digital Twin')}</h3>
            </div>
            <p style={{ color: '#94a3b8', fontSize: '0.82rem', lineHeight: 1.5 }}>
              {tr('Dedicated WebGL 3D isometric viewport. Interactive camera controls, road network geometry, and real Three.js rendering engine.')}
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#00f5d4', fontSize: '0.8rem', fontWeight: 600, marginTop: '16px' }}>
            {tr('Open 3D Viewer')} <ArrowRight size={14} />
          </div>
        </Link>

        <Link
          to="/simulation"
          style={{
            backgroundColor: '#0d1b38',
            border: '1px solid #1b2f5b',
            borderRadius: '8px',
            padding: '20px',
            textDecoration: 'none',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '10px' }}>
              <Cpu size={20} color="#ffd166" />
              <h3 style={{ fontSize: '1.05rem', fontWeight: 600, color: '#f8fafc' }}>{tr('Traffic simulation')}</h3>
            </div>
            <p style={{ color: '#94a3b8', fontSize: '0.82rem', lineHeight: 1.5 }}>
              {tr('Start a synthetic corridor run, advance it step by step and inspect recorded traffic data.')}
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#ffd166', fontSize: '0.8rem', fontWeight: 600, marginTop: '16px' }}>
            {tr('View Simulation Module')} <ArrowRight size={14} />
          </div>
        </Link>
      </div>
    </div>
  );
};

