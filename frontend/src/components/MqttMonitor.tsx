import { useEffect, useMemo, useRef, useState } from 'react';
import { useMqttMonitor, type MqttMonitorStatus } from '../hooks/useMqttMonitor';
import { hardwareLabel } from '../lib/format';
import type { MqttMonitorEvent } from '../types';

type DirectionFilter = 'all' | 'in' | 'out';

interface MqttMonitorProps {
  deviceId: string;
  deviceCode: string;
  deviceName: string;
  hardware: string;
  variant?: 'inline' | 'panel';
  enabled?: boolean;
}

const STATUS_LABELS: Record<MqttMonitorStatus, string> = {
  offline: 'OFFLINE',
  connecting: 'CONNESSIONE…',
  live: 'LIVE',
  reconnecting: 'RICONNESSIONE…',
  paused: 'IN PAUSA',
};

function padded(value: number, length = 2): string {
  return String(value).padStart(length, '0');
}

function eventTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return `${padded(date.getHours())}:${padded(date.getMinutes())}:${padded(
    date.getSeconds(),
  )}.${padded(date.getMilliseconds(), 3)}`;
}

function payloadText(payload: unknown): string | null {
  if (payload === null || payload === undefined) {
    return null;
  }
  if (typeof payload === 'string') {
    return payload;
  }
  try {
    return JSON.stringify(payload);
  } catch {
    return String(payload);
  }
}

function logLine(event: MqttMonitorEvent): string {
  const direction = event.direction === 'in' ? 'IN (dal dispositivo)' : 'OUT (verso il dispositivo)';
  const meta = [event.kind, event.channel, event.outcome].filter(Boolean).join(' ');
  const error = event.error ? ` ERR ${event.error}` : '';
  const payload = payloadText(event.payload);
  return `${event.recorded_at} ${direction} ${event.topic}${meta ? ` ${meta}` : ''}${error}${
    payload ? ` ${payload}` : ''
  }`;
}

export function MqttMonitor({
  deviceId,
  deviceCode,
  deviceName,
  hardware,
  variant = 'inline',
  enabled = true,
}: MqttMonitorProps) {
  const {
    messages,
    status,
    error,
    loading,
    notFound,
    hasMore,
    paused,
    pausedCount,
    retry,
    togglePause,
    clear,
    loadOlder,
  } = useMqttMonitor(deviceId, enabled);
  const [filter, setFilter] = useState<DirectionFilter>('all');
  const [showJump, setShowJump] = useState(false);
  const [toast, setToast] = useState<{ title: string; detail: string } | null>(null);
  const streamRef = useRef<HTMLDivElement>(null);
  const followTailRef = useRef(true);
  const toastTimerRef = useRef<number | null>(null);

  const visible = useMemo(
    () => (filter === 'all' ? messages : messages.filter((item) => item.direction === filter)),
    [filter, messages],
  );

  useEffect(() => {
    return () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const node = streamRef.current;
    if (!node) {
      return;
    }
    if (followTailRef.current) {
      node.scrollTop = node.scrollHeight;
      setShowJump(false);
    } else if (visible.length > 0) {
      setShowJump(true);
    }
  }, [filter, visible.length]);

  function handleScroll() {
    const node = streamRef.current;
    if (!node) {
      return;
    }
    const distance = node.scrollHeight - node.scrollTop - node.clientHeight;
    if (distance <= 34) {
      followTailRef.current = true;
      setShowJump(false);
    } else {
      followTailRef.current = false;
      if (visible.length > 0) {
        setShowJump(true);
      }
    }
  }

  function scrollToBottom() {
    const node = streamRef.current;
    followTailRef.current = true;
    setShowJump(false);
    if (node) {
      node.scrollTop = node.scrollHeight;
    }
  }

  async function handleLoadOlder() {
    const node = streamRef.current;
    const previousHeight = node?.scrollHeight ?? 0;
    const previousTop = node?.scrollTop ?? 0;
    followTailRef.current = false;
    await loadOlder();
    window.requestAnimationFrame(() => {
      if (node) {
        node.scrollTop = previousTop + (node.scrollHeight - previousHeight);
      }
    });
  }

  function handleDownload() {
    const filename = `mqtt-monitor-${deviceCode}.log`;
    const content = `${visible.map(logLine).join('\n')}${visible.length ? '\n' : ''}`;
    try {
      const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
      if (typeof URL.createObjectURL === 'function') {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = filename;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 0);
      }
    } catch {
      // The toast still reports the generated log even if browser download APIs are absent.
    }
    setToast({
      title: 'Log MQTT scaricato',
      detail: `${filename} · ${visible.length} messaggi`,
    });
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => setToast(null), 4000);
  }

  const stateLabel = STATUS_LABELS[status];
  const emptyTitle = notFound
    ? 'Dispositivo non trovato.'
    : filter === 'in'
      ? 'Nessun messaggio IN'
      : filter === 'out'
        ? 'Nessun messaggio OUT'
        : 'Nessun messaggio per questo dispositivo.';

  return (
    <div
      className={`mqtt-panel mqtt-${variant}`}
      data-status={status}
      aria-label={`MQTT monitor per ${deviceName}`}
    >
      <div className="mqtt-terminal">
        <div className="mqtt-terminal-head">
          <div className="mqtt-terminal-title">
            <b>MQTT MONITOR</b>
            <span>
              {hardwareLabel(hardware)} · {deviceCode}
            </span>
          </div>
          <span
            className={`mqtt-terminal-state${status === 'paused' ? ' is-paused' : ''}`}
            role="status"
            aria-live="polite"
          >
            {stateLabel}
          </span>
        </div>

        <div className="mqtt-terminal-toolbar" role="toolbar" aria-label="Controlli MQTT monitor">
          <div className="mqtt-filter-group" role="group" aria-label="Filtra direzione">
            {(['all', 'in', 'out'] as DirectionFilter[]).map((value) => (
              <button
                key={value}
                type="button"
                className="mqtt-btn"
                aria-pressed={filter === value}
                onClick={() => setFilter(value)}
              >
                {value === 'all' ? 'TUTTI' : value.toUpperCase()}
              </button>
            ))}
          </div>
          <span className="mqtt-toolbar-sep" aria-hidden="true" />
          <button
            type="button"
            className="mqtt-btn"
            aria-pressed={paused}
            onClick={togglePause}
          >
            {paused ? `RIPRENDI (${pausedCount})` : 'PAUSA FLUSSO'}
          </button>
          <button type="button" className="mqtt-btn" onClick={handleDownload}>
            SCARICA LOG
          </button>
          <button type="button" className="mqtt-btn" onClick={clear}>
            PULISCI
          </button>
          <span className="mqtt-legend">
            <b>{visible.length === 1 ? '1 messaggio' : `${visible.length} messaggi`}</b> · IN = dal dispositivo · OUT = verso il dispositivo
          </span>
        </div>

        {error && !notFound && (
          <div className="mqtt-errorbar" role="alert">
            <span>{error}</span>
            <button type="button" onClick={retry}>
              Riprova
            </button>
          </div>
        )}

        {hasMore && !notFound && (
          <div className="mqtt-older-row">
            <button type="button" className="mqtt-older" onClick={() => void handleLoadOlder()}>
              Carica precedenti
            </button>
          </div>
        )}

        <div
          className="mqtt-stream"
          ref={streamRef}
          tabIndex={0}
          role="log"
          aria-label={`Messaggi MQTT in tempo reale per ${deviceName}, dal dispositivo e verso il dispositivo`}
          aria-relevant="additions"
          onScroll={handleScroll}
        >
          {notFound ? (
            <div className="mqtt-empty">
              <b>Dispositivo non trovato.</b>
            </div>
          ) : visible.length === 0 ? (
            <div className="mqtt-empty">
              {loading ? (
                <>
                  <b>Connessione al flusso…</b>
                  <span>Recupero messaggi dal dispositivo.</span>
                </>
              ) : (
                <>
                  <b>{emptyTitle}</b>
                  <span>
                    I messaggi in arrivo e in uscita compariranno qui in tempo reale.
                  </span>
                </>
              )}
            </div>
          ) : (
            visible.map((event) => {
              const isError = event.outcome === 'rejected' || event.outcome === 'failed';
              const payload = payloadText(event.payload);
              const meta = [event.topic, event.kind, event.outcome, event.channel]
                .filter(Boolean)
                .join(' · ');
              return (
                <div
                  key={event.id}
                  className={`mqtt-entry${isError ? ' is-error' : ''}`}
                  data-direction={event.direction}
                  data-event-id={event.id}
                >
                  <div className="mqtt-entry-head">
                    <span className="mqtt-time">{eventTime(event.recorded_at)}</span>
                    <span className={`mqtt-dir ${event.direction}`}>
                      {event.direction === 'in' ? 'IN' : 'OUT'}
                    </span>
                    <span className="mqtt-topic">
                      {meta}
                      {isError && <span className="mqtt-err-tag"> ERR</span>}
                    </span>
                  </div>
                  {payload && <div className="mqtt-payload">{payload}</div>}
                  {event.error && <div className="mqtt-error-text">ERR: {event.error}</div>}
                </div>
              );
            })
          )}
        </div>

        {showJump && (
          <div className="mqtt-jump-row">
            <button type="button" className="mqtt-new-btn" onClick={scrollToBottom}>
              ↓ Torna ai messaggi più recenti
            </button>
          </div>
        )}

        <div className="mqtt-summary-note">
          Flusso MQTT in tempo reale · tutti i messaggi IN/OUT del dispositivo.
        </div>
      </div>

      <div className="toast-region mqtt-toast-region" aria-live="polite">
        {toast && (
          <div className="toast">
            <div>
              <strong>{toast.title}</strong>
              <small>{toast.detail}</small>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
