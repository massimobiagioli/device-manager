import type { DeviceListItem } from '../types';
import { statusLabel } from '../lib/format';

export function DeviceStatusBadge({ device }: { device: DeviceListItem }) {
  if (device.status === 'disabled') {
    return (
      <span className="badge badge-disabled">
        <span className="status-dot" aria-hidden="true" />
        {statusLabel('disabled')}
      </span>
    );
  }
  if (device.online) {
    return (
      <span className="badge badge-online">
        <span className="status-dot" aria-hidden="true" />
        {statusLabel('online')}
      </span>
    );
  }
  return (
    <span className="badge badge-offline">
      <span className="status-dot" aria-hidden="true" />
      {statusLabel('offline')}
    </span>
  );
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

export function DeviceTypeBadge({ isVirtual }: { isVirtual: boolean }) {
  return (
    <span className={`badge ${isVirtual ? 'badge-virtual' : 'badge-real'}`}>
      {isVirtual ? 'Virtuale' : 'Reale'}
    </span>
  );
}
