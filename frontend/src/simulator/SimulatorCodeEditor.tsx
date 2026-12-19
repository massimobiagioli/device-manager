import { useMemo, useRef, type KeyboardEvent } from 'react';
import type { SimulatorCompileDiagnostic } from './types';

interface SimulatorCodeEditorProps {
  code: string;
  language: string;
  onChange: (next: string) => void;
  diagnostics: SimulatorCompileDiagnostic[];
  readOnly?: boolean;
}

export function SimulatorCodeEditor({
  code,
  language,
  onChange,
  diagnostics,
  readOnly = false,
}: SimulatorCodeEditorProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const lines = useMemo(() => code.split('\n'), [code]);

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Tab') {
      event.preventDefault();
      const target = event.currentTarget;
      const start = target.selectionStart;
      const end = target.selectionEnd;
      const next = `${code.slice(0, start)}  ${code.slice(end)}`;
      onChange(next);
      window.requestAnimationFrame(() => {
        target.selectionStart = start + 2;
        target.selectionEnd = start + 2;
      });
      return;
    }
  }

  const errorLines = new Map<number, string>();
  for (const diagnostic of diagnostics) {
    if (diagnostic.severity === 'error' && !errorLines.has(diagnostic.line)) {
      errorLines.set(diagnostic.line, diagnostic.message);
    }
  }

  return (
    <div className="sim-code-editor">
      <div className="sim-code-gutter" aria-hidden="true">
        {lines.map((_, index) => (
          <span
            key={index}
            className={errorLines.has(index + 1) ? 'has-error' : undefined}
          >
            {index + 1}
          </span>
        ))}
      </div>
      <textarea
        ref={textareaRef}
        className="sim-code-textarea"
        aria-label="Contenuto file firmware"
        aria-describedby="sim-code-hint"
        spellCheck={false}
        wrap="off"
        readOnly={readOnly}
        value={code}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      <span id="sim-code-hint" className="sr-only">
        Editor file del progetto firmware ({language === 'c' ? 'C bare-metal' : language}). Ctrl+Invio avvia la simulazione, Ctrl+Shift+Invio la arresta. Tab inserisce due spazi.
      </span>
    </div>
  );
}
