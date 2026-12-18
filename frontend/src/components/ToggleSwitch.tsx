interface ToggleSwitchProps {
  id: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  activeLabel?: string;
  inactiveLabel?: string;
  ariaLabel?: string;
  describedBy?: string;
  invalid?: boolean;
  required?: boolean;
  disabled?: boolean;
}

export function ToggleSwitch({
  id,
  checked,
  onChange,
  activeLabel = 'Attivo',
  inactiveLabel = 'Disattivato',
  ariaLabel,
  describedBy,
  invalid = false,
  required = false,
  disabled = false,
}: ToggleSwitchProps) {
  return (
    <label className={`switch-control${disabled ? ' is-disabled' : ''}`} htmlFor={id}>
      <input
        id={id}
        type="checkbox"
        role="switch"
        aria-label={ariaLabel ?? activeLabel}
        aria-required={required || undefined}
        aria-invalid={invalid || undefined}
        aria-describedby={describedBy}
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="switch-track" aria-hidden="true">
        <span className="switch-thumb" />
      </span>
      <span className="switch-text">{checked ? activeLabel : inactiveLabel}</span>
    </label>
  );
}
