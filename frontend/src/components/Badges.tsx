import type { DeviceListItem } from '../types';
import { statusLabel } from '../lib/format';

export function DeviceStatusBadge({ device }: { device: DeviceListItem }) {
  if (device.status === 'disabled') {
    return <span className="badge badge-disabled">{statusLabel('disabled')}</span>;
  }
  if (device.online) {
    return <span className="badge badge-online">{statusLabel('online')}</span>;
  }
  return <span className="badge badge-offline">{statusLabel('offline')}</span>;
}

export function CommandStatusBadge({ status }: { status: string }) {
  const tone =
    status === 'succeeded'
      ? 'badge-online'
      : status === 'failed' || status === 'timeout'
        ? 'badge-error'
        : status === 'acked'
          ? 'badge-ok'
          : 'badge-neutral';
  return <span className={`badge ${tone}`}>{statusLabel(status)}</span>;
}
