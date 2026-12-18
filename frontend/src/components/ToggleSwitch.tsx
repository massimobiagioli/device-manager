interface ToggleSwitchProps {
  id: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  activeLabel?: string;
  inactiveLabel?: string;
}

export function ToggleSwitch({
  id,
  checked,
  onChange,
  activeLabel = 'Attivo',
  inactiveLabel = 'Disattivato',
}: ToggleSwitchProps) {
  return (
    <label className="switch-control" htmlFor={id}>
      <input
        id={id}
        type="checkbox"
        role="switch"
        aria-label={activeLabel}
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="switch-track" aria-hidden="true">
        <span className="switch-thumb" />
      </span>
      <span className="switch-text">{checked ? activeLabel : inactiveLabel}</span>
    </label>
  );
}
