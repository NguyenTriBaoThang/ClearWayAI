import { LanguageSwitch, useTranslation } from '@/i18n/Language';
import React from 'react';
import { useLocation } from 'react-router-dom';
import { TopBar } from './TopBar';
import { Sidebar } from './Sidebar';
import './operations.css';

interface OperationsShellProps {
  children: React.ReactNode;
}

export const OperationsShell: React.FC<OperationsShellProps> = ({ children }) => {
  const tr = useTranslation();
  const { pathname, search, hash, key } = useLocation();
  const main = React.useRef<HTMLElement>(null);
  React.useLayoutEffect(() => {
    const anchor = hash && document.getElementById(hash.slice(1));
    if (anchor) anchor.scrollIntoView({ block: 'start' });
    else main.current?.scrollTo(0, 0);
  }, [key, hash]);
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
          <span>{tr('3D Digital Twin')}</span>
          <b>{tr('Simulation only')}</b>
          <LanguageSwitch />
        </header>
      ) : (
        <TopBar />
      )}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        <Sidebar />
        <main
          ref={main}
          style={{
            flex: 1,
            minWidth: 0,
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
