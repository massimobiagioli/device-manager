import { BROKER_HOST, BROKER_PORT } from './files';

export type SimulationSessionState = 'idle' | 'running' | 'paused';

interface SimRunPanelProps {
  state: SimulationSessionState;
  elapsedMs: number;
  blockedReason: string | null;
  busy: boolean;
  notice: string | null;
  onRun: () => void;
  onStop: () => void;
}

function formatElapsed(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

const STATE_LABEL: Record<SimulationSessionState, string> = {
  idle: 'Pronta',
  running: 'In esecuzione',
  paused: 'In pausa',
};

export function SimRunPanel({
  state,
  elapsedMs,
  blockedReason,
  busy,
  notice,
  onRun,
  onStop,
}: SimRunPanelProps) {
  const stateLabel = STATE_LABEL[state];
  const runDisabled = state === 'running' || busy || Boolean(blockedReason);
  const stopDisabled = state === 'idle';

  let runTitle = 'Avvia il firmware e attiva il circuito (Ctrl+Invio)';
  if (blockedReason) {
    runTitle = blockedReason;
  } else if (busy) {
    runTitle = 'Avvio simulazione in corso...';
  } else if (state === 'running') {
    runTitle = 'Simulazione in esecuzione';
  } else if (state === 'paused') {
    runTitle = 'Riprendi il firmware e riattiva il circuito (Ctrl+Invio)';
  }

  const stopTitle =
    state === 'idle' ? 'Simulazione già arrestata' : 'Arresta simulazione (Ctrl+Shift+Invio)';


  const liveMessage = notice ? `${stateLabel}. ${notice}` : stateLabel;

  return (
    <div className="sim-run-shell">
      <div
        className={`run-panel run-panel-${state}`}
        role="group"
        aria-label={`Pulsantiera di simulazione: ${stateLabel.toLowerCase()}`}
      >
        <div className="run-meta">
          <span className="run-meta-title" aria-hidden="true">
            Pulsantiera
          </span>
          <div className="run-state-line">
            <span className={`run-led run-led-${state}`} aria-hidden="true" />
            <span className="run-state-text">{stateLabel}</span>
            <span className="run-timer" aria-label="Tempo simulazione">
              {formatElapsed(elapsedMs)}
            </span>
          </div>
        </div>
        <div className="run-actions">
          <button
            type="button"
            className="run-button run-button-run"
            onClick={onRun}
            disabled={runDisabled}
            title={runTitle}
            aria-label="RUN: avvia o riprendi simulazione"
            aria-keyshortcuts="Control+Enter Meta+Enter"
          >
            <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
              <path d="M4 2.5 13 8l-9 5.5V2.5Z" fill="currentColor" />
            </svg>
            <span>RUN</span>
          </button>
          <button
            type="button"
            className="run-button run-button-stop"
            onClick={onStop}
            disabled={stopDisabled}
            title={stopTitle}
            aria-label="STOP: arresta simulazione"
            aria-keyshortcuts="Control+Shift+Enter Meta+Shift+Enter"
          >
            <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
              <rect x="3" y="3" width="10" height="10" rx="1.2" fill="currentColor" />
            </svg>
            <span>STOP</span>
          </button>
        </div>
        <span className="sr-only" role="status" aria-live="polite">
          {liveMessage}
        </span>
      </div>
      <p className="sim-run-help">
        <span>
          <strong>RUN</strong> avvia il firmware e rende il circuito interattivo.{' '}
          <strong>STOP</strong> spegne il LED e torna alla modifica.
        </span>
        <span className={`sim-broker-state sim-broker-state-${state}`}>
          {state === 'running'
            ? `MQTT connesso · ${BROKER_HOST}:${BROKER_PORT}`
            : state === 'paused'
              ? `MQTT in pausa · ${BROKER_HOST}:${BROKER_PORT}`
              : 'MQTT non connesso'}
        </span>
      </p>
      {notice && (
        <span className="sim-run-toast" aria-hidden="true">
          {notice}
        </span>
      )}
    </div>
  );
}
