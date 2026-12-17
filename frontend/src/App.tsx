import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from 'react';
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { ApiError, getHealth, routerBasename } from './api';
import { CommandPage } from './pages/CommandPage';
import { DevicePage } from './pages/DevicePage';
import { DevicesPage } from './pages/DevicesPage';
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
          <button type="button" onClick={() => window.location.reload()}>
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

  const healthy = health?.status === 'ok' && !failed;
  return (
    <span
      className={`badge ${healthy ? 'badge-online' : 'badge-error'}`}
      role="status"
      aria-live="polite"
      title={health?.worker?.alive ? 'Worker attivo' : 'Worker non disponibile'}
    >
      {healthy ? 'Servizio ok' : 'Servizio non disponibile'}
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
        <div className="brand">
          <Link to="/devices">Device Manager</Link>
        </div>
        <nav aria-label="Navigazione principale">
          <NavLink to="/devices">Dispositivi</NavLink>
        </nav>
        <HealthIndicator />
      </header>
      <main id="main-content" className="app-main">
        <Routes>
          <Route path="/" element={<Navigate to="/devices" replace />} />
          <Route path="/devices" element={<DevicesPage />} />
          <Route path="/devices/:id" element={<DevicePage />} />
          <Route path="/commands/:id" element={<CommandPage />} />
          <Route
            path="*"
            element={
              <div className="empty-state">
                <h1>Pagina non trovata</h1>
                <Link to="/devices">Torna ai dispositivi</Link>
              </div>
            }
          />
        </Routes>
      </main>
      <footer className="app-footer muted">Device Manager · MagicBox</footer>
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
