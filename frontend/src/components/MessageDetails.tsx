import { formatDate, formatPayload, messageKindLabel, payloadSummary } from '../lib/format';
import type { MessageItem } from '../types';
import { ChevronRightIcon } from './Icons';

interface MessageDetailsProps {
  message: MessageItem;
}

export function MessageDetails({ message }: MessageDetailsProps) {
  const hasPayload = message.payload !== null && message.payload !== undefined;
  if (!message.error && !hasPayload) {
    return <span className="muted">—</span>;
  }

  const summary = message.error || payloadSummary(message.payload);
  const kindLabel = messageKindLabel(message.kind);
  const when = formatDate(message.received_at);

  return (
    <details className="message-details">
      <summary className="message-details-summary">
        <span className={`message-preview${message.error ? ' is-error' : ''}`} title={summary}>
          {summary}
        </span>
        <span className="details-toggle">
          <span className="details-toggle-text">Dettagli</span>
          <span className="sr-only">
            {' '}
            {kindLabel} del {when}
          </span>
          <ChevronRightIcon className="details-chevron" />
        </span>
      </summary>
      <div className="message-details-body">
        {message.error && <p className="message-error">{message.error}</p>}
        {hasPayload && (
          <>
            <span className="message-details-label">Payload JSON</span>
            <div
              className="message-payload-wrap"
              role="region"
              aria-label={`Payload JSON di ${kindLabel} del ${when}`}
              tabIndex={0}
            >
              <pre className="message-payload">{formatPayload(message.payload)}</pre>
            </div>
          </>
        )}
      </div>
    </details>
  );
}
