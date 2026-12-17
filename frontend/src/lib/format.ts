export function formatDate(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString();
}

export function formatTime(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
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
