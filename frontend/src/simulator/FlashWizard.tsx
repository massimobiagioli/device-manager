import { useEffect, useRef, useState } from 'react';
import { ApiError, apiErrorMessage } from '../api';
import type {
  SimulatorCompileResult,
  SimulatorDevice,
  SimulatorFlashResponse,
  SimulatorProject,
  SimulatorTemplate,
} from './types';
import { VirtualDeviceCreateForm } from './VirtualDeviceCreateForm';
import {
  validateVirtualDeviceFields,
  type VirtualDeviceFieldErrors,
} from './virtualDevice';

interface FlashWizardProps {
  open: boolean;
  project: SimulatorProject;
  templates: SimulatorTemplate[];
  boundDevice: SimulatorDevice | null;
  createName: string;
  createCode: string;
  createFieldErrors: VirtualDeviceFieldErrors;
  onClose: () => void;
  onCompile: () => Promise<SimulatorCompileResult>;
  onPromote: (input: { name: string; hardware_uid: string }) => Promise<SimulatorDevice>;
  onFlash: (simDeviceId: string) => Promise<SimulatorFlashResponse>;
  onTemplateChange: (templateId: string) => void;
  onCreateNameChange: (value: string) => void;
  onCreateCodeChange: (value: string) => void;
}

const STEP_LABELS = ['Verifica', 'Compila', 'Destinazione', 'Flash'];

export function FlashWizard({
  open,
  project,
  templates,
  boundDevice,
  createName,
  createCode,
  createFieldErrors,
  onClose,
  onCompile,
  onPromote,
  onFlash,
  onTemplateChange,
  onCreateNameChange,
  onCreateCodeChange,
}: FlashWizardProps) {
  const [step, setStep] = useState(1);
  const [compiling, setCompiling] = useState(false);
  const [compileResult, setCompileResult] = useState<SimulatorCompileResult | null>(null);
  const [targetDevice, setTargetDevice] = useState<SimulatorDevice | null>(null);
  const [flashing, setFlashing] = useState(false);
  const [flashResult, setFlashResult] = useState<SimulatorFlashResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [localErrors, setLocalErrors] = useState<VirtualDeviceFieldErrors>({});
  const busy = compiling || flashing;
  const headingRef = useRef<HTMLHeadingElement>(null);

  const template = templates.find(
    (item) =>
      item.hardware === project.hardware &&
      item.firmware_version === project.firmwareVersion,
  );
  const mergedErrors = { ...createFieldErrors, ...localErrors };
  const destination = targetDevice || boundDevice;
  const destinationFirmwareCode =
    destination?.firmware_code || template?.firmware_code || '—';

  useEffect(() => {
    if (!open) {
      return;
    }
    setStep(1);
    setCompiling(false);
    setCompileResult(null);
    setTargetDevice(boundDevice);
    setFlashing(false);
    setFlashResult(null);
    setError(null);
    setLocalErrors({});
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
    if (boundDevice) {
      setTargetDevice(boundDevice);
      setFlashResult(null);
      setStep(4);
      return;
    }
    const errors = validateVirtualDeviceFields(createName, createCode);
    setLocalErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }
    setFlashing(true);
    try {
      const created = await onPromote({ name: createName, hardware_uid: createCode });
      setTargetDevice(created);
      setLocalErrors({});
      setFlashResult(null);
      setStep(4);
    } catch (err) {
      const message = apiErrorMessage(err, 'Creazione del dispositivo virtuale non riuscita.');
      if (
        err instanceof ApiError &&
        (err.code === 'device_code_conflict' || err.code === 'invalid_device_code')
      ) {
        setLocalErrors({ code: message });
      } else {
        setError(message);
      }
    } finally {
      setFlashing(false);
    }
  }

  async function runFlash() {
    if (!destination) {
      setError('Nessun dispositivo virtuale collegato al progetto.');
      return;
    }
    setFlashing(true);
    setError(null);
    try {
      const result = await onFlash(destination.id);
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
              {boundDevice ? (
                <>
                  <p className="muted">
                    Il Flash viene eseguito sul dispositivo virtuale collegato al progetto.
                  </p>
                  <dl className="summary-grid flash-destination-summary">
                    <div>
                      <dt>Nome dispositivo</dt>
                      <dd>{boundDevice.name}</dd>
                    </div>
                    <div>
                      <dt>Codice dispositivo</dt>
                      <dd>
                        <code>{boundDevice.hardware_uid}</code>
                      </dd>
                    </div>
                    <div>
                      <dt>Tipo</dt>
                      <dd>
                        <span className="badge badge-virtual">Virtuale</span>
                      </dd>
                    </div>
                    <div>
                      <dt>Hardware</dt>
                      <dd>{boundDevice.hardware}</dd>
                    </div>
                    <div>
                      <dt>Firmware</dt>
                      <dd>{boundDevice.firmware_version}</dd>
                    </div>
                    <div>
                      <dt>Codice firmware</dt>
                      <dd>{destinationFirmwareCode}</dd>
                    </div>
                  </dl>
                </>
              ) : (
                <>
                  <p className="muted">
                    Il progetto non è ancora collegato a un dispositivo virtuale: compila le
                    proprietà e crealo per eseguire il Flash.
                  </p>
                  <VirtualDeviceCreateForm
                    idPrefix="flash-create"
                    templates={templates}
                    name={createName}
                    code={createCode}
                    hardware={project.hardware}
                    firmwareVersion={project.firmwareVersion}
                    fieldErrors={mergedErrors}
                    disabled={flashing}
                    onNameChange={(value) => {
                      setLocalErrors((previous) => ({ ...previous, name: undefined }));
                      onCreateNameChange(value);
                    }}
                    onCodeChange={(value) => {
                      setLocalErrors((previous) => ({ ...previous, code: undefined }));
                      onCreateCodeChange(value);
                    }}
                    onTemplateChange={(templateId) => {
                      setCompileResult(null);
                      onTemplateChange(templateId);
                    }}
                  />
                </>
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
                    Destinazione: <strong>{destination?.name}</strong>{' '}
                    {destination ? `(${destination.hardware_uid})` : ''}.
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
              disabled={flashing}
            >
              {flashing ? 'Preparazione...' : boundDevice ? 'Avanti' : 'Crea e continua'}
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
