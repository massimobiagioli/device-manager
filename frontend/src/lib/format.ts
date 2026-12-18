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

export function formatPayload(payload: unknown): string {
  if (payload === null || payload === undefined) {
    return '';
  }
  try {
    return JSON.stringify(payload, null, 2);
  } catch {
    return String(payload);
  }
}

function formatSummaryValue(value: unknown): string {
  if (value === null) {
    return 'null';
  }
  if (Array.isArray(value)) {
    return `[${value.length}]`;
  }
  if (typeof value === 'object') {
    return `{${Object.keys(value as Record<string, unknown>).length}}`;
  }
  return String(value);
}

export function payloadSummary(payload: unknown): string {
  if (payload === null || payload === undefined) {
    return 'Nessun payload';
  }
  if (Array.isArray(payload)) {
    return `${payload.length} elementi`;
  }
  if (typeof payload !== 'object') {
    return String(payload);
  }

  const record = payload as Record<string, unknown>;
  const keys = Object.keys(record);
  if (keys.length === 0) {
    return 'Oggetto vuoto';
  }

  if (typeof record.hardware_uid === 'string') {
    const robotfile = record.robotfile;
    if (robotfile && typeof robotfile === 'object' && !Array.isArray(robotfile)) {
      const name = (robotfile as Record<string, unknown>).name;
      if (typeof name === 'string' && name) {
        return `${record.hardware_uid} · ${name}`;
      }
    }
    return record.hardware_uid;
  }

  if ('uptime_s' in record || 'firmware_version' in record) {
    const parts: string[] = [];
    if (typeof record.uptime_s === 'number') {
      parts.push(`uptime ${record.uptime_s} s`);
    }
    if (typeof record.firmware_version === 'string') {
      parts.push(`firmware ${record.firmware_version}`);
    }
    if (parts.length > 0) {
      return parts.join(' · ');
    }
  }

  const shown = keys.slice(0, 3).map((key) => `${key}: ${formatSummaryValue(record[key])}`);
  if (keys.length > 3) {
    shown.push(`+${keys.length - 3} campi`);
  }
  return shown.join(' · ');
}

export interface FormattedRobotFile {
  content: string;
  extension: 'json' | 'yaml';
}

export function formatRobotFile(raw: string): FormattedRobotFile {
  const trimmed = raw.trim();
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    try {
      return {
        content: JSON.stringify(JSON.parse(trimmed), null, 2),
        extension: 'json',
      };
    } catch {
      // Keep the stored source unchanged if it is not valid JSON.
    }
  }
  return { content: raw, extension: 'yaml' };
}
