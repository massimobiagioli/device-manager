import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
  type ReactNode,
} from 'react';
import {
  MAX_ROBOTFILE_BYTES,
  formatRobotfileYamlText,
  robotfileErrorText,
  validateRobotfileYaml,
  type RobotfileYamlError,
} from './robotfileYaml';

interface RobotFileYamlEditorProps {
  value: string;
  error: RobotfileYamlError | null;
  generatedC: string;
  readOnly?: boolean;
  onChange: (next: string) => void;
}

type ToastKind = 'ok' | 'error';

interface ToastMessage {
  kind: ToastKind;
  title: string;
  detail?: string;
}

function highlightValue(value: string, prefix: string): ReactNode[] {
  if (!value) {
    return [];
  }
  let commentIndex = -1;
  let quote: '"' | "'" | null = null;
  for (let index = 0; index < value.length; index += 1) {
    const ch = value[index];
    if (quote === '"') {
      if (ch === '\\') {
        index += 1;
      } else if (ch === '"') {
        quote = null;
      }
      continue;
    }
    if (quote === "'") {
      if (ch === "'" && value[index + 1] === "'") {
        index += 1;
      } else if (ch === "'") {
        quote = null;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (ch === '#' && (index === 0 || /\s/.test(value[index - 1]))) {
      commentIndex = index;
      break;
    }
  }
  const body = commentIndex >= 0 ? value.slice(0, commentIndex) : value;
  const comment = commentIndex >= 0 ? value.slice(commentIndex) : '';
  const nodes: ReactNode[] = [];
  const quoted = body.match(/^("(?:\\.|[^"\\])*"|'(?:''|[^'])*')(.*)$/);
  if (quoted) {
    nodes.push(
      <span key={`${prefix}-str`} className="sim-yaml-token-str">
        {quoted[1]}
      </span>,
    );
    if (quoted[2]) {
      nodes.push(quoted[2]);
    }
  } else {
    const bool = body.match(
      /^(true|false|True|False|TRUE|FALSE|null|Null|NULL|~|\[\]|\{\})(?=$|\s)(.*)$/,
    );
    if (bool) {
      nodes.push(
        <span key={`${prefix}-bool`} className="sim-yaml-token-bool">
          {bool[1]}
        </span>,
      );
      if (bool[2]) {
        nodes.push(bool[2]);
      }
    } else {
      const number = body.match(
        /^([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(?=$|\s)(.*)$/,
      );
      if (number) {
        nodes.push(
          <span key={`${prefix}-num`} className="sim-yaml-token-num">
            {number[1]}
          </span>,
        );
        if (number[2]) {
          nodes.push(number[2]);
        }
      } else if (body) {
        nodes.push(body);
      }
    }
  }
  if (comment) {
    nodes.push(
      <span key={`${prefix}-comment`} className="sim-yaml-token-comment">
        {comment}
      </span>,
    );
  }
  return nodes;
}

function renderHighlightedLine(line: string, index: number): ReactNode {
  if (/^\s*#/.test(line)) {
    return (
      <span className="sim-yaml-token-comment" key={`comment-${index}`}>
        {line}
      </span>
    );
  }
  const keyMatch = line.match(/^(\s*)(-\s+)?([A-Za-z0-9_.-]+)(:)(\s*)(.*)$/);
  if (keyMatch) {
    return (
      <>
        {keyMatch[1]}
        {keyMatch[2] ? (
          <span className="sim-yaml-token-dash">{keyMatch[2]}</span>
        ) : null}
        <span className="sim-yaml-token-key">{keyMatch[3]}</span>
        <span className="sim-yaml-token-punct">{keyMatch[4]}</span>
        {keyMatch[5]}
        {highlightValue(keyMatch[6] ?? '', `line-${index}`)}
      </>
    );
  }
  const dashMatch = line.match(/^(\s*)(-\s+)(.*)$/);
  if (dashMatch) {
    return (
      <>
        {dashMatch[1]}
        <span className="sim-yaml-token-dash">{dashMatch[2]}</span>
        {highlightValue(dashMatch[3] ?? '', `line-${index}`)}
      </>
    );
  }
  return highlightValue(line, `line-${index}`);
}

export function RobotFileYamlEditor({
  value,
  error,
  generatedC,
  readOnly = false,
  onChange,
}: RobotFileYamlEditorProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const highlightRef = useRef<HTMLPreElement>(null);
  const gutterRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const toastTimerRef = useRef<number | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const lines = useMemo(() => value.split('\n'), [value]);
  const byteCount = useMemo(() => new TextEncoder().encode(value).length, [value]);
  const hasError = Boolean(importError || error);
  const errorText = importError || (error ? robotfileErrorText(error) : '');

  useEffect(() => {
    setImportError(null);
  }, [value]);

  useEffect(
    () => () => {
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
    },
    [],
  );

  function showToast(kind: ToastKind, title: string, detail?: string) {
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    setToast({ kind, title, detail });
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, 5200);
  }

  function closeToast() {
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    setToast(null);
  }

  function syncScroll() {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    if (highlightRef.current) {
      highlightRef.current.scrollTop = textarea.scrollTop;
      highlightRef.current.scrollLeft = textarea.scrollLeft;
    }
    if (gutterRef.current) {
      gutterRef.current.style.transform = `translateY(${-textarea.scrollTop}px)`;
    }
  }

  function focusEditor() {
    window.requestAnimationFrame(() => {
      textareaRef.current?.focus();
    });
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Escape') {
      event.currentTarget.blur();
      return;
    }
    if (event.key === 'Tab') {
      event.preventDefault();
      if (readOnly) {
        return;
      }
      const target = event.currentTarget;
      const start = target.selectionStart;
      const end = target.selectionEnd;
      const next = `${value.slice(0, start)}  ${value.slice(end)}`;
      onChange(next);
      window.requestAnimationFrame(() => {
        target.selectionStart = start + 2;
        target.selectionEnd = start + 2;
      });
      return;
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      const result = validateRobotfileYaml(value);
      if (result.valid) {
        showToast('ok', 'RobotFile salvato', 'YAML valido · robotfile.h aggiornato.');
      } else {
        showToast(
          'error',
          'RobotFile non salvato',
          `Correggi prima l’errore a riga ${result.line}.`,
        );
      }
    }
  }

  function handleFormat() {
    const formatted = formatRobotfileYamlText(value);
    setImportError(null);
    onChange(formatted);
    const result = validateRobotfileYaml(formatted);
    if (result.valid) {
      showToast(
        'ok',
        'YAML formattato',
        'Indentazione a 2 spazi, spazi finali rimossi, newline finale aggiunto.',
      );
    }
    focusEditor();
  }

  function handleExport() {
    const content = value.endsWith('\n') ? value : `${value}\n`;
    const blob = new Blob([content], { type: 'text/yaml;charset=utf-8' });
    const canObjectUrl = typeof URL.createObjectURL === 'function';
    const url = canObjectUrl ? URL.createObjectURL(blob) : '';
    const anchor = document.createElement('a');
    anchor.href = url || `data:text/yaml;charset=utf-8,${encodeURIComponent(content)}`;
    anchor.download = 'robotfile.yaml';
    anchor.rel = 'noopener';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    if (canObjectUrl) {
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    }
    showToast(
      'ok',
      'RobotFile esportato: robotfile.yaml',
      'Apri il file in VS Code, modificalo e reimportalo con “Importa”.',
    );
  }

  function openImportPicker() {
    if (readOnly) {
      return;
    }
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
      fileInputRef.current.click();
    }
  }

  async function handleImportFile(file: File) {
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    if (file.size > MAX_ROBOTFILE_BYTES) {
      const message = 'Import non riuscito: il file supera il limite di 64 KiB.';
      setImportError(message);
      showToast('error', 'Import non riuscito', 'Il file supera il limite di 64 KiB.');
      return;
    }
    const name = file.name || 'robotfile.yaml';
    const lower = name.toLowerCase();
    const type = (file.type || '').toLowerCase();
    const acceptedType =
      type === 'text/yaml' ||
      type === 'application/yaml' ||
      type === 'application/x-yaml' ||
      type === 'text/x-yaml';
    if (!lower.endsWith('.yaml') && !lower.endsWith('.yml') && !acceptedType) {
      const message = `Import non riuscito (${name}): formato file non supportato. Il RobotFile corrente non è stato modificato.`;
      setImportError(message);
      showToast('error', 'Import non riuscito: File non valido', name);
      return;
    }
    let text: string;
    try {
      text = await file.text();
      if (typeof text !== 'string') {
        throw new Error('Contenuto non testuale.');
      }
    } catch {
      setImportError('Import non riuscito: impossibile leggere il file.');
      showToast('error', 'Import non riuscito', 'Impossibile leggere il file.');
      return;
    }
    if (new TextEncoder().encode(text).length > MAX_ROBOTFILE_BYTES) {
      const message = 'Import non riuscito: il file supera il limite di 64 KiB.';
      setImportError(message);
      showToast('error', 'Import non riuscito', 'Il file supera il limite di 64 KiB.');
      return;
    }
    const formatted = formatRobotfileYamlText(text);
    const result = validateRobotfileYaml(formatted);
    if (!result.valid) {
      const message = result.message.endsWith('.')
        ? result.message
        : `${result.message}.`;
      setImportError(
        `Import non riuscito (${name}) · riga ${result.line}, colonna ${result.column}: ${message} Il RobotFile corrente non è stato modificato.`,
      );
      showToast('error', 'Import non riuscito: File non valido', name);
      return;
    }
    setImportError(null);
    onChange(formatted);
    showToast(
      'ok',
      `RobotFile importato: ${name} · YAML valido · robotfile.h aggiornato.`,
    );
    focusEditor();
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    void handleImportFile(file);
  }

  const statusLabel = error ? 'YAML non valido' : 'YAML valido';

  return (
    <section className="sim-yaml-shell">
      <div className="sim-yaml-head">
        <div>
          <h3 id="sim-yaml-heading">RobotFile YAML</h3>
        </div>
        <div
          className="sim-yaml-toolbar"
          role="toolbar"
          aria-label="Azioni RobotFile YAML"
        >
          <span
            className={`sim-yaml-status ${error ? 'is-invalid' : 'is-valid'}`}
            role="status"
            aria-live="polite"
          >
            {statusLabel}
          </span>
          <button
            type="button"
            className="secondary sim-yaml-action"
            title="Formatta YAML (2 spazi, niente spazi finali)"
            onClick={handleFormat}
            disabled={readOnly}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d="M4 6h16M4 12h10M4 18h13" />
            </svg>
            Formatta
          </button>
          <button
            type="button"
            className="secondary sim-yaml-action"
            title="Esporta RobotFile YAML (.yaml) per VS Code"
            aria-label="Esporta RobotFile YAML"
            onClick={handleExport}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 3v12M7 10l5 5 5-5M4 20h16" />
            </svg>
            Esporta
          </button>
          <button
            type="button"
            className="secondary sim-yaml-action"
            title="Importa RobotFile YAML (.yaml) da VS Code"
            aria-label="Importa RobotFile YAML"
            onClick={openImportPicker}
            disabled={readOnly}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 15V3M7 8l5-5 5 5M4 20h16" />
            </svg>
            Importa
          </button>
          <input
            ref={fileInputRef}
            type="file"
            className="sr-only"
            accept=".yaml,.yml,text/yaml,application/yaml,application/x-yaml"
            aria-label="Scegli file RobotFile YAML da importare"
            onChange={handleFileChange}
            disabled={readOnly}
          />
        </div>
      </div>

      <div className="sim-yaml-editor">
        <div className="sim-yaml-grid">
          <div className="sim-yaml-gutter" aria-hidden="true">
            <div ref={gutterRef}>
              {lines.map((_, index) => (
                <span key={index}>{index + 1}</span>
              ))}
            </div>
          </div>
          <div className="sim-yaml-edit-wrap">
            <pre
              ref={highlightRef}
              className="sim-yaml-highlight"
              aria-hidden="true"
            >
              {lines.map((line, index) => (
                <span key={index}>
                  {renderHighlightedLine(line, index)}
                  {index < lines.length - 1 ? '\n' : ''}
                </span>
              ))}
            </pre>
            <textarea
              ref={textareaRef}
              className="sim-yaml-textarea"
              aria-label="RobotFile YAML"
              aria-describedby={
                hasError ? 'sim-yaml-help sim-yaml-error' : 'sim-yaml-help'
              }
              aria-invalid={error ? true : undefined}
              spellCheck={false}
              wrap="off"
              readOnly={readOnly}
              value={value}
              onChange={(event) => {
                setImportError(null);
                onChange(event.target.value);
              }}
              onKeyDown={handleKeyDown}
              onScroll={syncScroll}
            />
          </div>
        </div>
        {hasError && (
          <div
            id="sim-yaml-error"
            className="sim-yaml-errorbar"
            role="alert"
            tabIndex={-1}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 3l9 16H3L12 3z" />
              <path d="M12 9v5M12 17h.01" />
            </svg>
            <span>{errorText}</span>
          </div>
        )}
        <div className="sim-yaml-foot">
          <span id="sim-yaml-help">
            YAML v1 · indentazione 2 spazi · <kbd>Tab</kbd> inserisce 2 spazi ·{' '}
            <kbd>Ctrl</kbd>+<kbd>S</kbd> salva · max 64 KiB
          </span>
          <span className="sim-yaml-stats">
            {lines.length} {lines.length === 1 ? 'riga' : 'righe'} · {byteCount} byte
          </span>
        </div>
      </div>

      <details className="sim-yaml-generated">
        <summary>Codice C generato in robotfile.h (static const char ROBOTFILE_YAML[])</summary>
        <pre aria-label="Codice C generato in robotfile.h">{generatedC}</pre>
      </details>

      {toast && (
        <div className="toast-region" aria-live="polite" aria-atomic="true">
          <div className={`toast${toast.kind === 'error' ? ' toast-error' : ''}`} role="status">
            <span className="toast-icon" aria-hidden="true">
              {toast.kind === 'ok' ? (
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M20 6 9 17l-5-5" />
                </svg>
              ) : (
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M12 3l9 16H3L12 3z" />
                  <path d="M12 9v5M12 17h.01" />
                </svg>
              )}
            </span>
            <div>
              <strong>{toast.title}</strong>
              {toast.detail && <small>{toast.detail}</small>}
            </div>
            <button
              type="button"
              className="toast-close"
              aria-label="Chiudi notifica"
              onClick={closeToast}
            >
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M6 6l12 12M18 6 6 18" />
              </svg>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
