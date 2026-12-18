import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from 'react';
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import { ApiError, getHealth, routerBasename } from './api';
import {
  CloseIcon,
  DevicesIcon,
  FirmwareIcon,
  HardwareIcon,
  MenuIcon,
  SimulatorIcon,
} from './components/Icons';
import { CommandPage } from './pages/CommandPage';
import { DevicePage } from './pages/DevicePage';
import { DevicesPage } from './pages/DevicesPage';
import { FirmwarePage } from './pages/FirmwarePage';
import { HardwarePage } from './pages/HardwarePage';
import { SimulatorPage } from './pages/SimulatorPage';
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

function Brand() {
  return (
    <Link className="brand" to="/devices" aria-label="Device Manager, vai ai dispositivi">
      <span className="brand-mark" aria-hidden="true">
        DM
      </span>
      <span className="brand-text">
        <span className="brand-name">Device Manager</span>
        <span className="brand-sub">MagicBox IoT</span>
      </span>
    </Link>
  );
}

function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  const closeMenu = () => setMenuOpen(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!menuOpen) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [menuOpen]);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Vai al contenuto
      </a>
      <header className="mobile-topbar">
        <button
          type="button"
          className="menu-toggle"
          aria-label={menuOpen ? 'Chiudi menu' : 'Apri menu'}
          aria-controls="app-sidebar"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? <CloseIcon /> : <MenuIcon />}
        </button>
        <Brand />
      </header>
      <div className="app-layout">
        <aside
          id="app-sidebar"
          className={`app-sidebar${menuOpen ? ' is-open' : ''}`}
          aria-label="Navigazione laterale"
        >
          <div className="sidebar-brand">
            <Brand />
          </div>
          <nav aria-label="Navigazione principale" className="main-nav">
            <p className="nav-section-label" id="nav-section-operations">
              Operatività
            </p>
            <NavLink to="/devices" onClick={closeMenu} aria-describedby="nav-section-operations">
              <DevicesIcon className="nav-icon" />
              <span>Dispositivi</span>
            </NavLink>
            <NavLink to="/simulator" onClick={closeMenu} aria-describedby="nav-section-operations">
              <SimulatorIcon className="nav-icon" />
              <span>Simulatore</span>
            </NavLink>
            <p className="nav-section-label" id="nav-section-catalog">
              Catalogo
            </p>
            <NavLink to="/hardware" onClick={closeMenu} aria-describedby="nav-section-catalog">
              <HardwareIcon className="nav-icon" />
              <span>Hardware</span>
            </NavLink>
            <NavLink to="/firmware" onClick={closeMenu} aria-describedby="nav-section-catalog">
              <FirmwareIcon className="nav-icon" />
              <span>Firmware</span>
            </NavLink>
          </nav>
          <div className="sidebar-footer">
            <div className="sidebar-health">
              <HealthIndicator />
            </div>
            <span className="sidebar-footer-note">Console operativa</span>
          </div>
        </aside>
        {menuOpen ? (
          <button
            type="button"
            className="sidebar-backdrop"
            aria-label="Chiudi il menu laterale"
            onClick={closeMenu}
          />
        ) : null}
        <div className="app-content">
          <main id="main-content" className="app-main" tabIndex={-1}>
            <Routes>
              <Route path="/" element={<Navigate to="/devices" replace />} />
              <Route path="/devices" element={<DevicesPage />} />
              <Route path="/devices/:id" element={<DevicePage />} />
              <Route path="/hardware" element={<HardwarePage />} />
              <Route path="/firmware" element={<FirmwarePage />} />
              <Route path="/simulator" element={<SimulatorPage />} />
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
          <footer className="app-footer muted">
            Device Manager · MagicBox · Console operativa
          </footer>
        </div>
      </div>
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
