import React from 'react';
import { useLocation } from 'react-router-dom';
import { TopBar } from './TopBar';
import { Sidebar } from './Sidebar';

interface OperationsShellProps {
  children: React.ReactNode;
}

export const OperationsShell: React.FC<OperationsShellProps> = ({ children }) => {
  const { pathname, search } = useLocation();
  const view = new URLSearchParams(search).get('view');
  const hcmc = pathname === '/digital-twin' && view !== 'SINGLE' && view !== 'SPLIT_COMPARISON';
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100vh',
        width: '100vw',
        overflow: 'hidden',
        backgroundColor: '#070d1e',
      }}
    >
      {hcmc ? (
        <header className="twin-header">
          <img src="/logo.jpg" width="32" height="32" alt="" />
          <strong>CLEARWAY AI</strong>
          <span>3D Digital Twin</span>
          <b>Simulation only</b>
        </header>
      ) : <TopBar />}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        <Sidebar />
        <main
          style={{
            flex: 1,
            overflowY: 'auto',
            position: 'relative',
            backgroundColor: '#070d1e',
          }}
        >
          {children}
        </main>
      </div>
    </div>
  );
};

