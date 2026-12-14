import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { OperationsShell } from './layout/OperationsShell';
import { HomePage } from './pages/HomePage';
import { CommandCenter } from './features/dispatch/CommandCenter';
import { DashboardPage } from './pages/DashboardPage';
import { DigitalTwinPage } from './pages/DigitalTwinPage';
import { SimulationPage } from './pages/SimulationPage';
import { ExperimentsPage } from './pages/ExperimentsPage';
import { SettingsPage } from './pages/SettingsPage';
import { CitizenPage } from './features/citizen/CitizenPage';
import { CameraWall } from './features/cameras/CameraWall';

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <OperationsShell>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/dispatch" element={<CommandCenter />} />
          <Route path="/advisories" element={<CitizenPage />} />
          <Route path="/cameras" element={<CameraWall />} />
          <Route path="/digital-twin" element={<DigitalTwinPage />} />
          <Route path="/simulation" element={<SimulationPage />} />
          <Route path="/experiments" element={<ExperimentsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </OperationsShell>
    </BrowserRouter>
  );
};

export default App;

