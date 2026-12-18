import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from 'react';
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { ApiError, getHealth, routerBasename } from './api';
import { CommandPage } from './pages/CommandPage';
import { DevicePage } from './pages/DevicePage';
import { DevicesPage } from './pages/DevicesPage';
import { FirmwarePage } from './pages/FirmwarePage';
import { HardwarePage } from './pages/HardwarePage';
import type { HealthResponse } from './types';

class ErrorBoundary extends Component<{ children: ReactNode }, { hasError: boolean }> {
  state = { hasError: false };

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('UI error boundary', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="error-banner" role="alert">
          <h1>Errore nell'interfaccia</h1>
          <p>Qualcosa è andato storto durante il rendering.</p>
          <button type="button" className="primary" onClick={() => window.location.reload()}>
            Ricarica
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function HealthIndicator() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function check() {
      try {
        const response = await getHealth();
        if (!cancelled) {
          setHealth(response);
          setFailed(false);
        }
      } catch (error) {
        if (!cancelled) {
          setFailed(true);
          if (error instanceof ApiError) {
            setHealth(null);
          }
        }
      }
    }
    void check();
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'hidden') {
        void check();
      }
    }, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const serviceOk = health?.status === 'ok' && !failed;
  const checking = health === null && !failed;
  const workerAlive = health?.worker?.alive;
  const healthy = serviceOk && workerAlive !== false;
  const badgeClass = checking
    ? 'badge-neutral'
    : healthy
      ? 'badge-online'
      : serviceOk
        ? 'badge-warning'
        : 'badge-error';
  return (
    <span
      className={`badge health-badge ${badgeClass}`}
      role="status"
      aria-live="polite"
      title={
        checking
          ? 'Verifica dello stato del servizio in corso'
          : healthy
            ? 'Servizio e worker attivi'
            : serviceOk
              ? 'Servizio attivo, worker non disponibile'
              : 'Servizio non disponibile'
      }
    >
      <span className="status-dot" aria-hidden="true" />
      {checking
        ? 'Verifica servizio...'
        : healthy
          ? 'Servizio ok'
          : serviceOk
            ? 'Worker non disponibile'
            : 'Servizio non disponibile'}
    </span>
  );
}

function AppShell() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Vai al contenuto
      </a>
      <header className="app-header">
        <div className="app-header-inner">
          <Link className="brand" to="/devices" aria-label="Device Manager, vai ai dispositivi">
            <span className="brand-mark" aria-hidden="true">
              DM
            </span>
            <span className="brand-text">
              <span className="brand-name">Device Manager</span>
              <span className="brand-sub">MagicBox IoT</span>
            </span>
          </Link>
          <nav aria-label="Navigazione principale" className="main-nav">
            <NavLink to="/devices">Dispositivi</NavLink>
            <NavLink to="/hardware">Hardware</NavLink>
            <NavLink to="/firmware">Firmware</NavLink>
          </nav>
          <HealthIndicator />
        </div>
      </header>
      <main id="main-content" className="app-main" tabIndex={-1}>
        <Routes>
          <Route path="/" element={<Navigate to="/devices" replace />} />
          <Route path="/devices" element={<DevicesPage />} />
          <Route path="/devices/:id" element={<DevicePage />} />
          <Route path="/hardware" element={<HardwarePage />} />
          <Route path="/firmware" element={<FirmwarePage />} />
          <Route path="/commands/:id" element={<CommandPage />} />
          <Route
            path="*"
            element={
              <div className="empty-state">
                <h1>Pagina non trovata</h1>
                <p>Il collegamento non corrisponde a una pagina della console.</p>
                <Link className="button-link" to="/devices">
                  Torna ai dispositivi
                </Link>
              </div>
            }
          />
        </Routes>
      </main>
      <footer className="app-footer muted">Device Manager · MagicBox · Console operativa</footer>
    </div>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter basename={routerBasename}>
        <AppShell />
      </BrowserRouter>
    </ErrorBoundary>
  );
}
