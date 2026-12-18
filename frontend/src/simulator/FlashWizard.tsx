import { useEffect, useMemo, useRef, useState } from 'react';
import { apiErrorMessage } from '../api';
import type {
  SimulatorCompileResult,
  SimulatorDevice,
  SimulatorFlashResponse,
  SimulatorProject,
  SimulatorTemplate,
} from './types';

interface FlashWizardProps {
  open: boolean;
  project: SimulatorProject;
  templates: SimulatorTemplate[];
  simDevices: SimulatorDevice[];
  onClose: () => void;
  onCompile: () => Promise<SimulatorCompileResult>;
  onPromote: (name: string) => Promise<SimulatorDevice>;
  onFlash: (simDeviceId: string) => Promise<SimulatorFlashResponse>;
}

const STEP_LABELS = ['Verifica', 'Compila', 'Destinazione', 'Flash'];

export function FlashWizard({
  open,
  project,
  templates,
  simDevices,
  onClose,
  onCompile,
  onPromote,
  onFlash,
}: FlashWizardProps) {
  const [step, setStep] = useState(1);
  const [targetMode, setTargetMode] = useState<'existing' | 'new'>('new');
  const [existingId, setExistingId] = useState('');
  const [newName, setNewName] = useState(project.name);
  const [compiling, setCompiling] = useState(false);
  const [compileResult, setCompileResult] = useState<SimulatorCompileResult | null>(null);
  const [targetDevice, setTargetDevice] = useState<SimulatorDevice | null>(null);
  const [flashing, setFlashing] = useState(false);
  const [flashResult, setFlashResult] = useState<SimulatorFlashResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = compiling || flashing;
  const headingRef = useRef<HTMLHeadingElement>(null);

  const matchingDevices = useMemo(
    () =>
      simDevices.filter(
        (device) =>
          device.hardware === project.hardware &&
          device.firmware_version === project.firmwareVersion,
      ),
    [project.firmwareVersion, project.hardware, simDevices],
  );
  const template = templates.find(
    (item) =>
      item.hardware === project.hardware &&
      item.firmware_version === project.firmwareVersion,
  );

  useEffect(() => {
    if (!open) {
      return;
    }
    const matching = simDevices.filter(
      (device) =>
        device.hardware === project.hardware &&
        device.firmware_version === project.firmwareVersion,
    );
    const preferred = matching.find((device) => device.id === project.virtualDeviceId);
    setStep(1);
    setTargetMode(preferred ? 'existing' : 'new');
    setExistingId(preferred?.id || matching[0]?.id || '');
    setNewName(project.name || 'Virtual device');
    setCompiling(false);
    setCompileResult(null);
    setTargetDevice(preferred || null);
    setFlashing(false);
    setFlashResult(null);
    setError(null);
    window.requestAnimationFrame(() => headingRef.current?.focus());
    // Reset only when the wizard opens.
  }, [open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) {
        onClose();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [busy, onClose, open]);

  if (!open) {
    return null;
  }

  async function runCompile() {
    setCompiling(true);
    setError(null);
    try {
      const result = await onCompile();
      setCompileResult(result);
    } catch (err) {
      setError(apiErrorMessage(err, 'Compilazione firmware non riuscita.'));
    } finally {
      setCompiling(false);
    }
  }

  async function goToFlash() {
    setError(null);
    if (targetMode === 'existing') {
      const existing = matchingDevices.find((device) => device.id === existingId);
      if (!existing) {
        setError('Seleziona un virtual device compatibile.');
        return;
      }
      setTargetDevice(existing);
      setFlashResult(null);
      setStep(4);
      return;
    }
    if (!newName.trim()) {
      setError('Inserisci un nome per il nuovo virtual device.');
      return;
    }
    setFlashing(true);
    try {
      const created = await onPromote(newName.trim());
      setTargetDevice(created);
      setTargetMode('existing');
      setExistingId(created.id);
      setFlashResult(null);
      setStep(4);
    } catch (err) {
      setError(apiErrorMessage(err, 'Creazione del virtual device non riuscita.'));
    } finally {
      setFlashing(false);
    }
  }

  async function runFlash() {
    if (!targetDevice) {
      setError('Nessun virtual device selezionato.');
      return;
    }
    setFlashing(true);
    setError(null);
    try {
      const result = await onFlash(targetDevice.id);
      setFlashResult(result);
      setTargetDevice(result.device);
    } catch (err) {
      setError(apiErrorMessage(err, 'Flash del firmware non riuscito.'));
    } finally {
      setFlashing(false);
    }
  }

  return (
    <div className="flash-overlay" role="presentation">
      <div
        className="flash-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="flash-wizard-title"
      >
        <div className="flash-header">
          <div>
            <p className="eyebrow">Procedura guidata</p>
            <h2 id="flash-wizard-title" ref={headingRef} tabIndex={-1}>
              Flash firmware
            </h2>
          </div>
          <button
            type="button"
            className="secondary"
            onClick={onClose}
            disabled={busy}
            aria-label="Chiudi procedura guidata Flash"
          >
            Chiudi
          </button>
        </div>

        <ol className="flash-steps" aria-label="Passaggi del Flash">
          {STEP_LABELS.map((label, index) => {
            const number = index + 1;
            return (
              <li
                key={label}
                className={`flash-step${step === number ? ' is-current' : ''}${step > number ? ' is-done' : ''}`}
                aria-current={step === number ? 'step' : undefined}
              >
                <span className="flash-step-number">{number}</span>
                <span>{label}</span>
              </li>
            );
          })}
        </ol>

        <div className="flash-body">
          {error && (
            <p className="error-banner" role="alert">
              {error}
            </p>
          )}

          {step === 1 && (
            <section aria-labelledby="flash-step1-title" className="flash-section">
              <h3 id="flash-step1-title">Verifica configurazione</h3>
              <dl className="summary-grid">
                <div>
                  <dt>Board / Hardware</dt>
                  <dd>{project.hardware}</dd>
                </div>
                <div>
                  <dt>Versione firmware</dt>
                  <dd>{project.firmwareVersion}</dd>
                </div>
                <div>
                  <dt>Linguaggio</dt>
                  <dd>C bare-metal</dd>
                </div>
                <div>
                  <dt>Circuito</dt>
                  <dd>
                    {project.components.length} componenti · {project.wires.length} fili
                  </dd>
                </div>
              </dl>
              {template ? (
                <p className="muted">
                  Template disponibile: {template.description}. Hardware e firmware sono attivi
                  nel catalogo.
                </p>
              ) : (
                <p className="error-banner" role="alert">
                  Nessun template attivo per {project.hardware} {project.firmwareVersion}.
                  Seleziona un template valido prima di eseguire il Flash.
                </p>
              )}
              <p className="muted">
                RobotFile statico: deve essere definito in <code>ROBOTFILE_YAML</code> dentro
                il progetto C bare-metal e superare la verifica di compatibilità con hardware,
                firmware, board e pin.
              </p>
              <p className="warning-banner" role="note">
                <strong>Flash virtuale (test lab).</strong> Il firmware viene compilato dal
                compilatore virtuale e caricato sul virtual device simulato: nessun hardware
                fisico viene programmato.
              </p>
            </section>
          )}

          {step === 2 && (
            <section aria-labelledby="flash-step2-title" className="flash-section">
              <h3 id="flash-step2-title">Compila il firmware</h3>
              <p className="muted">
                Precompilazione di {project.hardware} {project.firmwareVersion} (
                C bare-metal).
              </p>
              <div className="button-row">
                <button
                  type="button"
                  className="primary"
                  onClick={() => void runCompile()}
                  disabled={compiling}
                >
                  {compiling ? 'Compilazione...' : compileResult ? 'Ricompila' : 'Compila firmware'}
                </button>
              </div>
              {compileResult && (
                <div
                  className={compileResult.success ? 'success-banner' : 'error-banner'}
                  role="status"
                >
                  <p>
                    {compileResult.success
                      ? 'Compilazione riuscita.'
                      : 'Compilazione non riuscita: correggi gli errori nel codice.'}
                  </p>
                  {compileResult.success && (
                    <p className="muted">
                      {compileResult.artifact_id} · {compileResult.size_bytes} byte · checksum{' '}
                      <code>{compileResult.checksum?.slice(0, 12)}…</code>
                    </p>
                  )}
                  {compileResult.diagnostics.length > 0 && (
                    <ul className="flash-diagnostics">
                      {compileResult.diagnostics.map((item, index) => (
                        <li key={`${item.line}-${item.column}-${index}`}>
                          riga {item.line}, colonna {item.column}: {item.message}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </section>
          )}

          {step === 3 && (
            <section aria-labelledby="flash-step3-title" className="flash-section">
              <h3 id="flash-step3-title">Destinazione del Flash</h3>
              {matchingDevices.length > 0 && (
                <label className="flash-radio">
                  <input
                    type="radio"
                    name="flash-target"
                    checked={targetMode === 'existing'}
                    onChange={() => {
                      setTargetMode('existing');
                      setError(null);
                    }}
                  />
                  <span>Usa un virtual device esistente</span>
                </label>
              )}
              {targetMode === 'existing' && matchingDevices.length > 0 && (
                <div className="field">
                  <label htmlFor="flash-existing-device">Virtual device</label>
                  <select
                    id="flash-existing-device"
                    value={existingId}
                    onChange={(event) => setExistingId(event.target.value)}
                  >
                    {matchingDevices.map((device) => (
                      <option key={device.id} value={device.id}>
                        {device.name} · {device.hardware_uid}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <label className="flash-radio">
                <input
                  type="radio"
                  name="flash-target"
                  checked={targetMode === 'new'}
                  onChange={() => {
                    setTargetMode('new');
                    setError(null);
                  }}
                />
                <span>Crea un nuovo virtual device</span>
              </label>
              {targetMode === 'new' && (
                <div className="field">
                  <label htmlFor="flash-new-name">Nome virtual device</label>
                  <input
                    id="flash-new-name"
                    value={newName}
                    onChange={(event) => setNewName(event.target.value)}
                    placeholder="Es. Serra virtuale"
                    autoComplete="off"
                  />
                </div>
              )}
            </section>
          )}

          {step === 4 && (
            <section aria-labelledby="flash-step4-title" className="flash-section">
              <h3 id="flash-step4-title">Flash sul virtual device</h3>
              {flashResult ? (
                <div className="success-banner" role="status">
                  <p>
                    <strong>Flash completato.</strong> Firmware caricato su{' '}
                    {flashResult.device.name}.
                  </p>
                  <p>
                    {flashResult.compile.artifact_id} · {flashResult.compile.size_bytes} byte ·
                    checksum <code>{flashResult.compile.checksum?.slice(0, 12)}…</code>
                  </p>
                </div>
              ) : (
                <>
                  <p className="muted">
                    Destinazione: <strong>{targetDevice?.name}</strong>{' '}
                    {targetDevice ? `(${targetDevice.hardware_uid})` : ''}.
                  </p>
                  <button
                    type="button"
                    className="primary"
                    onClick={() => void runFlash()}
                    disabled={flashing}
                  >
                    {flashing ? 'Flash in corso...' : 'Avvia Flash'}
                  </button>
                  {flashing && (
                    <p className="muted" role="status">
                      Preparazione firmware, caricamento e verifica sul virtual device...
                    </p>
                  )}
                </>
              )}
            </section>
          )}
        </div>

        <div className="flash-footer button-row">
          {step > 1 && !flashResult && (
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setError(null);
                setStep(step - 1);
              }}
              disabled={busy}
            >
              Indietro
            </button>
          )}
          <div className="flash-footer-spacer" />
          {step < 3 && (
            <button
              type="button"
              className="primary"
              onClick={() => setStep(step + 1)}
              disabled={(step === 1 && !template) || (step === 2 && !compileResult?.success)}
            >
              Avanti
            </button>
          )}
          {step === 3 && (
            <button
              type="button"
              className="primary"
              onClick={() => void goToFlash()}
              disabled={flashing || (targetMode === 'existing' && !existingId)}
            >
              {flashing ? 'Preparazione...' : targetMode === 'new' ? 'Crea e continua' : 'Avanti'}
            </button>
          )}
          {step === 4 && flashResult && (
            <button type="button" className="primary" onClick={onClose}>
              Fine
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
