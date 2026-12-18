function parseDate(value: string | null | undefined): Date | null {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = parseDate(value);
  if (!date) {
    return value;
  }
  return date.toLocaleString('it-IT', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatTime(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = parseDate(value);
  if (!date) {
    return value;
  }
  return date.toLocaleTimeString('it-IT', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    active: 'Attivo',
    disabled: 'Disabilitato',
    online: 'Online',
    offline: 'Offline',
    pending: 'In attesa',
    sent: 'Inviato',
    acked: 'Confermato',
    succeeded: 'Riuscito',
    failed: 'Fallito',
    timeout: 'Timeout',
  };
  return labels[status] || status;
}

export function hardwareLabel(hardware: string): string {
  const labels: Record<string, string> = {
    esp32: 'ESP32',
    rpi_pico: 'Raspberry Pi Pico',
  };
  return labels[hardware] || hardware;
}

export function messageKindLabel(kind: string): string {
  const labels: Record<string, string> = {
    enroll: 'Registrazione',
    register: 'Registro dispositivo',
    heartbeat: 'Heartbeat',
    channel_data: 'Dati canale',
    command_ack: 'Conferma comando',
    command_result: 'Esito comando',
  };
  return labels[kind] || kind;
}

export function messageOutcomeLabel(outcome: string): string {
  const labels: Record<string, string> = {
    ok: 'Accettato',
    rejected: 'Rifiutato',
    duplicate: 'Duplicato',
  };
  return labels[outcome] || outcome;
}

export function payloadPreview(payload: unknown): string {
  if (payload === null || payload === undefined) {
    return '—';
  }
  try {
    return JSON.stringify(payload);
  } catch {
    return String(payload);
  }
}
