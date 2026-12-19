import type { SimulatorTemplate } from './types';
import type { VirtualDeviceFieldErrors } from './virtualDevice';

interface VirtualDeviceCreateFormProps {
  idPrefix: string;
  templates: SimulatorTemplate[];
  name: string;
  code: string;
  hardware: string;
  firmwareVersion: string;
  fieldErrors: VirtualDeviceFieldErrors;
  disabled?: boolean;
  onNameChange: (value: string) => void;
  onCodeChange: (value: string) => void;
  onTemplateChange: (templateId: string) => void;
}

export function VirtualDeviceCreateForm({
  idPrefix,
  templates,
  name,
  code,
  hardware,
  firmwareVersion,
  fieldErrors,
  disabled = false,
  onNameChange,
  onCodeChange,
  onTemplateChange,
}: VirtualDeviceCreateFormProps) {
  const hardwareOptions = [...new Set(templates.map((item) => item.hardware))];
  const firmwareOptions = templates.filter((item) => item.hardware === hardware);
  const selectedTemplate = templates.find(
    (item) => item.hardware === hardware && item.firmware_version === firmwareVersion,
  );
  const firmwareCode = selectedTemplate?.firmware_code?.trim() || '—';

  function handleHardwareChange(nextHardware: string) {
    const options = templates.filter((item) => item.hardware === nextHardware);
    const chosen =
      options.find((item) => item.firmware_version === firmwareVersion) || options[0];
    if (chosen) {
      onTemplateChange(chosen.id);
    }
  }

  function handleFirmwareChange(nextVersion: string) {
    const chosen = templates.find(
      (item) => item.hardware === hardware && item.firmware_version === nextVersion,
    );
    if (chosen) {
      onTemplateChange(chosen.id);
    }
  }

  return (
    <div className="sim-device-create-form">
      <div className="sim-device-form-grid">
        <div className="field">
          <label htmlFor={`${idPrefix}-name`}>Nome dispositivo</label>
          <input
            id={`${idPrefix}-name`}
            value={name}
            onChange={(event) => onNameChange(event.target.value)}
            maxLength={128}
            autoComplete="off"
            disabled={disabled}
            aria-invalid={fieldErrors.name ? 'true' : undefined}
          />
          {fieldErrors.name && (
            <p className="field-error" role="alert">
              {fieldErrors.name}
            </p>
          )}
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-code`}>Codice dispositivo</label>
          <input
            id={`${idPrefix}-code`}
            value={code}
            onChange={(event) => onCodeChange(event.target.value)}
            autoComplete="off"
            spellCheck={false}
            disabled={disabled}
            aria-invalid={fieldErrors.code ? 'true' : undefined}
            aria-describedby={`${idPrefix}-code-help`}
          />
          <p className="field-help" id={`${idPrefix}-code-help`}>
            8–64 caratteri tra lettere, numeri, - e _. Unicità verificata dal server.
          </p>
          {fieldErrors.code && (
            <p className="field-error" role="alert">
              {fieldErrors.code}
            </p>
          )}
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-hardware`}>Hardware</label>
          <select
            id={`${idPrefix}-hardware`}
            value={hardware}
            onChange={(event) => handleHardwareChange(event.target.value)}
            disabled={disabled}
          >
            {hardwareOptions.map((codeOption) => (
              <option key={codeOption} value={codeOption}>
                {codeOption}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-firmware`}>Firmware</label>
          <select
            id={`${idPrefix}-firmware`}
            value={firmwareVersion}
            onChange={(event) => handleFirmwareChange(event.target.value)}
            disabled={disabled}
          >
            {firmwareOptions.map((item) => (
              <option key={item.id} value={item.firmware_version}>
                {item.firmware_version}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-firmware-code`}>Codice firmware</label>
          <input
            id={`${idPrefix}-firmware-code`}
            value={firmwareCode}
            readOnly
            className="sim-readonly-input"
          />
        </div>
        <div className="field">
          <label htmlFor={`${idPrefix}-type`}>Tipo</label>
          <input
            id={`${idPrefix}-type`}
            value="Virtuale"
            readOnly
            className="sim-readonly-input"
          />
        </div>
      </div>
    </div>
  );
}
