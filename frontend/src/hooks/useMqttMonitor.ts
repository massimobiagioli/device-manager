import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ApiError,
  apiErrorMessage,
  listMqttMonitor,
  mqttMonitorStreamUrl,
} from '../api';
import type { MqttMonitorEvent } from '../types';

export type MqttMonitorConnectionStatus =
  | 'offline'
  | 'connecting'
  | 'live'
  | 'reconnecting';
export type MqttMonitorStatus = MqttMonitorConnectionStatus | 'paused';

const MAX_MESSAGES = 500;
const MAX_PAUSED_BUFFER = 250;
const STREAM_ERROR = 'Connessione al flusso interrotta. Riconnessione automatica…';

function normalizeEvent(event: MqttMonitorEvent): MqttMonitorEvent {
  return { ...event, id: String(event.id) };
}

export interface UseMqttMonitorResult {
  messages: MqttMonitorEvent[];
  status: MqttMonitorStatus;
  connectionStatus: MqttMonitorConnectionStatus;
  error: string | null;
  loading: boolean;
  notFound: boolean;
  hasMore: boolean;
  paused: boolean;
  pausedCount: number;
  retry: () => void;
  togglePause: () => void;
  clear: () => void;
  loadOlder: () => Promise<void>;
}

export function useMqttMonitor(
  deviceId: string,
  enabled: boolean,
): UseMqttMonitorResult {
  const [messages, setMessages] = useState<MqttMonitorEvent[]>([]);
  const [connectionStatus, setConnectionStatus] =
    useState<MqttMonitorConnectionStatus>('offline');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [notFound, setNotFound] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [paused, setPaused] = useState(false);
  const [pausedCount, setPausedCount] = useState(0);
  const [retryNonce, setRetryNonce] = useState(0);

  const messagesRef = useRef<MqttMonitorEvent[]>([]);
  const pausedBufferRef = useRef<MqttMonitorEvent[]>([]);
  const pausedRef = useRef(false);
  const seenIdsRef = useRef<Set<string>>(new Set());
  const lastEventIdRef = useRef<string | null>(null);
  const deviceIdRef = useRef<string | null>(null);
  const sessionRef = useRef(0);
  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const connectedRef = useRef(false);
  const attemptsRef = useRef(0);

  const commitMessages = useCallback(
    (updater: (current: MqttMonitorEvent[]) => MqttMonitorEvent[]) => {
      const next = updater(messagesRef.current).slice(-MAX_MESSAGES);
      messagesRef.current = next;
      setMessages(next);
    },
    [],
  );

  const appendEvents = useCallback(
    (incoming: MqttMonitorEvent[]) => {
      if (incoming.length === 0) {
        return;
      }
      commitMessages((current) => {
        const known = new Set(current.map((item) => item.id));
        const fresh = incoming.filter((item) => !known.has(item.id));
        if (fresh.length === 0) {
          return current;
        }
        fresh.forEach((item) => {
          known.add(item.id);
          seenIdsRef.current.add(item.id);
        });
        return [...current, ...fresh];
      });
    },
    [commitMessages],
  );

  const resetForDevice = useCallback(() => {
    messagesRef.current = [];
    setMessages([]);
    pausedBufferRef.current = [];
    pausedRef.current = false;
    setPaused(false);
    setPausedCount(0);
    seenIdsRef.current.clear();
    lastEventIdRef.current = null;
    setHasMore(false);
    setError(null);
    setNotFound(false);
  }, []);

  useEffect(() => {
    const sessionId = ++sessionRef.current;
    const closeConnections = () => {
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (pollTimerRef.current !== null) {
        window.clearTimeout(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      connectedRef.current = false;
    };

    if (!enabled) {
      closeConnections();
      pausedBufferRef.current = [];
      pausedRef.current = false;
      setPaused(false);
      setPausedCount(0);
      setLoading(false);
      setConnectionStatus('offline');
      return closeConnections;
    }

    const sameDevice = deviceIdRef.current === deviceId;
    deviceIdRef.current = deviceId;
    if (!sameDevice) {
      resetForDevice();
    }
    setError(null);
    setLoading(true);
    setConnectionStatus('connecting');
    attemptsRef.current = 0;

    const receive = (raw: MqttMonitorEvent) => {
      if (sessionId !== sessionRef.current) {
        return;
      }
      const event = normalizeEvent(raw);
      if (!event.id || seenIdsRef.current.has(event.id)) {
        return;
      }
      seenIdsRef.current.add(event.id);
      lastEventIdRef.current = event.id;
      if (pausedRef.current) {
        const nextBuffer = [...pausedBufferRef.current, event].slice(-MAX_PAUSED_BUFFER);
        pausedBufferRef.current = nextBuffer;
        setPausedCount(nextBuffer.length);
        return;
      }
      appendEvents([event]);
    };

    const startPolling = () => {
      const poll = async () => {
        if (sessionId !== sessionRef.current) {
          return;
        }
        try {
          const response = await listMqttMonitor(deviceId, { limit: 500 });
          if (sessionId !== sessionRef.current) {
            return;
          }
          const items = response.items.map(normalizeEvent);
          const maxId = items.length ? items[items.length - 1].id : null;
          lastEventIdRef.current = maxId;
          receiveNew(items);
          connectedRef.current = true;
          attemptsRef.current = 0;
          setError(null);
          setConnectionStatus('live');
        } catch (err) {
          if (sessionId !== sessionRef.current) {
            return;
          }
          connectedRef.current = false;
          if (err instanceof ApiError && err.status === 404) {
            setNotFound(true);
            setConnectionStatus('offline');
            return;
          }
          setConnectionStatus('reconnecting');
          setError(STREAM_ERROR);
        } finally {
          if (sessionId === sessionRef.current) {
            pollTimerRef.current = window.setTimeout(() => {
              void poll();
            }, 3000);
          }
        }
      };
      void poll();
    };

    const receiveNew = (items: MqttMonitorEvent[]) => {
      if (sessionId !== sessionRef.current) {
        return;
      }
      const fresh = items.filter((item) => !seenIdsRef.current.has(item.id));
      if (fresh.length === 0) {
        return;
      }
      fresh.forEach((item) => {
        seenIdsRef.current.add(item.id);
        lastEventIdRef.current = item.id;
      });
      if (pausedRef.current) {
        const nextBuffer = [...pausedBufferRef.current, ...fresh].slice(-MAX_PAUSED_BUFFER);
        pausedBufferRef.current = nextBuffer;
        setPausedCount(nextBuffer.length);
      } else {
        appendEvents(fresh);
      }
    };

    const connectStream = () => {
      if (sessionId !== sessionRef.current) {
        return;
      }
      if (typeof EventSource === 'undefined') {
        startPolling();
        return;
      }
      const source = new EventSource(mqttMonitorStreamUrl(deviceId, lastEventIdRef.current));
      eventSourceRef.current = source;
      const onOpen = () => {
        if (sessionId !== sessionRef.current) {
          source.close();
          return;
        }
        connectedRef.current = true;
        attemptsRef.current = 0;
        setError(null);
        setConnectionStatus('live');
      };
      const onMqtt = (event: Event) => {
        try {
          const parsed = JSON.parse(String((event as MessageEvent).data)) as MqttMonitorEvent;
          receive(parsed);
        } catch {
          // Ignore malformed stream frames; the next event or replay recovers.
        }
      };
      const onError = () => {
        source.close();
        if (eventSourceRef.current === source) {
          eventSourceRef.current = null;
        }
        if (sessionId !== sessionRef.current) {
          return;
        }
        connectedRef.current = false;
        attemptsRef.current += 1;
        setConnectionStatus('reconnecting');
        if (attemptsRef.current >= 3) {
          setError(STREAM_ERROR);
        }
        const delay = Math.min(10000, attemptsRef.current * 1000);
        reconnectTimerRef.current = window.setTimeout(() => {
          if (sessionId === sessionRef.current) {
            connectStream();
          }
        }, delay);
      };
      source.onopen = onOpen;
      source.addEventListener('mqtt', onMqtt);
      source.onmessage = onMqtt;
      source.onerror = onError;
    };

    const loadAndStart = async () => {
      try {
        if (messagesRef.current.length === 0) {
          const history = await listMqttMonitor(deviceId, { limit: 200 });
          if (sessionId !== sessionRef.current) {
            return;
          }
          const items = history.items.map(normalizeEvent);
          items.forEach((item) => seenIdsRef.current.add(item.id));
          commitMessages(() => items);
          lastEventIdRef.current = items.length ? items[items.length - 1].id : null;
          setHasMore(history.has_more);
        }
      } catch (err) {
        if (sessionId !== sessionRef.current) {
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
          setLoading(false);
          setConnectionStatus('offline');
          return;
        }
        setLoading(false);
        setConnectionStatus('reconnecting');
        setError(
          apiErrorMessage(err, 'Connessione al flusso interrotta. Riconnessione automatica…'),
        );
        return;
      }
      if (sessionId !== sessionRef.current) {
        return;
      }
      setLoading(false);
      connectStream();
    };

    void loadAndStart();
    return closeConnections;
  }, [appendEvents, commitMessages, deviceId, enabled, resetForDevice, retryNonce]);

  const retry = useCallback(() => {
    attemptsRef.current = 0;
    setError(null);
    setRetryNonce((value) => value + 1);
  }, []);

  const togglePause = useCallback(() => {
    if (pausedRef.current) {
      const buffered = pausedBufferRef.current;
      pausedBufferRef.current = [];
      pausedRef.current = false;
      setPaused(false);
      setPausedCount(0);
      if (buffered.length > 0) {
        appendEvents(buffered);
      }
      setConnectionStatus((current) => {
        if (!connectedRef.current) {
          return current === 'offline' ? 'reconnecting' : current;
        }
        return 'live';
      });
    } else {
      pausedRef.current = true;
      setPaused(true);
    }
  }, [appendEvents]);

  const clear = useCallback(() => {
    messagesRef.current = [];
    seenIdsRef.current.clear();
    pausedBufferRef.current = [];
    setMessages([]);
    setPausedCount(0);
    setHasMore(false);
    setError(null);
  }, []);

  const loadOlder = useCallback(async () => {
    if (!hasMore || !deviceId || notFound) {
      return;
    }
    const oldest = messagesRef.current[0];
    if (!oldest) {
      return;
    }
    try {
      const response = await listMqttMonitor(deviceId, {
        limit: 200,
        before_id: oldest.id,
      });
      if (deviceIdRef.current !== deviceId) {
        return;
      }
      const items = response.items.map(normalizeEvent).filter((item) => {
        if (seenIdsRef.current.has(item.id)) {
          return false;
        }
        seenIdsRef.current.add(item.id);
        return true;
      });
      if (items.length > 0) {
        commitMessages((current) => [...items, ...current]);
      }
      setHasMore(response.has_more);
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setNotFound(true);
        return;
      }
      setError(apiErrorMessage(err, 'Impossibile caricare i messaggi precedenti.'));
    }
  }, [commitMessages, deviceId, hasMore, notFound]);

  return {
    messages,
    status: paused ? 'paused' : connectionStatus,
    connectionStatus,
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
  };
}
