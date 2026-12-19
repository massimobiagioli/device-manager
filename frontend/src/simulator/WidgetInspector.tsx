import { useEffect, useState } from 'react';
import { ToggleSwitch } from '../components/ToggleSwitch';
import {
  BOARD_COLOR_OPTIONS,
  BREADBOARD_COLOR_OPTIONS,
  RESISTOR_PRESETS,
  VOLTAGE_OPTIONS,
  WIDGET_COLOR_OPTIONS,
  WIRE_COLOR_OPTIONS,
  ESP8266_PINS,
  autoDerivedLabel,
  breadboardColorOption,
  breadboardPinCount,
  breadboardPinGroups,
  clampBreadboardColumns,
  clampBreadboardRows,
  componentDefinition,
  componentDisplayLabel,
  componentMount,
  componentPorts,
  componentProperties,
  defaultLabelForComponent,
  defaultWidgetProperties,
  formatResistance,
  formatVoltage,
  resistorColorBands,
  resolvePortId,
  updateWidgetProperties,
  widgetColorOption,
  wireColorLabel,
} from './circuit';
import type {
  CircuitComponent,
  CircuitWire,
  ComponentKind,
  ContactType,
  WidgetColor,
  WidgetProperties,
} from './types';

interface WidgetInspectorProps {
  component: CircuitComponent | null;
  wire: CircuitWire | null;
  components: CircuitComponent[];
  wires: CircuitWire[];
  onUpdate: (next: CircuitComponent) => void;
  onUnseat: () => void;
  onResizeBreadboard: (next: CircuitComponent, wireIds: string[]) => void;
  onUpdateWire: (next: CircuitWire) => void;
  onAddWireBend: () => void;
  onRemoveWireBend: (bendId: string) => void;
  onStraightenWire: () => void;
  onRotate: () => void;
  onDelete: () => void;
}

const KIND_LABELS: Record<ComponentKind, string> = {
  breadboard: 'Breadboard',
  board: 'Board',
  led: 'LED',
  resistor: 'Resistenza',
  pushbutton: 'Pulsante',
  power: 'Alimentazione',
};

function PaletteSwatch({ color }: { color: string }) {
  return <span className="sim-swatch-dot" style={{ background: color }} aria-hidden="true" />;
}

function endpointLabel(
  components: CircuitComponent[],
  componentId: string,
  portId: string,
): string {
  const target = components.find((item) => item.id === componentId);
  if (!target) {
    return `${componentId} · ${portId}`;
  }
  return `${componentDisplayLabel(target)} · ${portId}`;
}

export function WidgetInspector({
  component,
  wire,
  components,
  wires,
  onUpdate,
  onUnseat,
  onResizeBreadboard,
  onUpdateWire,
  onAddWireBend,
  onRemoveWireBend,
  onStraightenWire,
  onRotate,
  onDelete,
}: WidgetInspectorProps) {
  const [resistanceDraft, setResistanceDraft] = useState('220');
  const [rowsDraft, setRowsDraft] = useState('10');
  const [columnsDraft, setColumnsDraft] = useState('30');
  const [pendingResize, setPendingResize] = useState<{
    rows: number;
    columns: number;
    wireIds: string[];
    removedCount: number;
  } | null>(null);

  const componentId = component?.id;
  const resistance = component ? componentProperties(component).resistanceOhm || 220 : 220;
  const resistorBands = component?.kind === 'resistor' ? resistorColorBands(resistance) : [];
  const mount = component ? componentMount(components, component.id) : null;

  useEffect(() => {
    setResistanceDraft(String(resistance));
  }, [componentId, resistance]);

  const breadboardRows = clampBreadboardRows(componentProperties(component || { kind: 'breadboard', id: '', x: 0, y: 0, rotation: 0 }).rows ?? 10);
  const breadboardColumns = clampBreadboardColumns(componentProperties(component || { kind: 'breadboard', id: '', x: 0, y: 0, rotation: 0 }).columns ?? 30);

  useEffect(() => {
    if (component?.kind === 'breadboard') {
      setRowsDraft(String(breadboardRows));
      setColumnsDraft(String(breadboardColumns));
      setPendingResize(null);
    }
  }, [componentId, component?.kind, breadboardRows, breadboardColumns]);

  if (!component && wire) {
    const bends = wire.bends || [];
    return (
      <aside className="sim-inspector" aria-label="Proprietà filo">
        <div className="sim-inspector-header">
          <h3>Proprietà filo</h3>
          <span className="badge badge-neutral">Filo</span>
        </div>
        <div className="sim-inspector-widget">
          <div className="sim-inspector-title">
            <span
              className="sim-palette-glyph sim-wire-inspector-glyph"
              aria-hidden="true"
              style={{ background: wire.color }}
            />
            <div>
              <strong>Filo {wireColorLabel(wire.color)}</strong>
              <span className="muted sim-inspector-subtitle">
                {bends.length === 0
                  ? 'Nessuna piega'
                  : `${bends.length} ${bends.length === 1 ? 'piega' : 'pieghe'}`}
              </span>
            </div>
          </div>

          <dl className="sim-property-meta" aria-label="Proprietà generali filo">
            <div>
              <dt>Da</dt>
              <dd>
                {endpointLabel(components, wire.from.componentId, wire.from.portId)}
              </dd>
            </div>
            <div>
              <dt>A</dt>
              <dd>
                {endpointLabel(components, wire.to.componentId, wire.to.portId)}
              </dd>
            </div>
            <div>
              <dt>Pieghe</dt>
              <dd>{bends.length}</dd>
            </div>
            <div>
              <dt>Identificativo</dt>
              <dd>
                <code>{wire.id}</code>
              </dd>
            </div>
          </dl>

          <fieldset className="sim-property-group">
            <legend>Colore filo</legend>
            <div className="sim-swatch-grid">
              {WIRE_COLOR_OPTIONS.map((option) => (
                <button
                  key={option.color}
                  type="button"
                  className={`sim-swatch-option${wire.color === option.color ? ' is-active' : ''}`}
                  aria-pressed={wire.color === option.color}
                  onClick={() => onUpdateWire({ ...wire, color: option.color })}
                >
                  <PaletteSwatch color={option.color} />
                  <span>{option.label}</span>
                </button>
              ))}
            </div>
            <p className="sim-property-help">
              Il colore del filo viene salvato nel progetto e usato anche nel Playbook.
            </p>
          </fieldset>

          <div className="sim-property-group">
            <span className="sim-property-legend">Pieghe del filo</span>
            <p className="sim-property-help sim-wire-help">
              Trascina il filo nella canvas per tirarlo e creare una piega. Trascina una maniglia
              per spostarla, usa le frecce sulla maniglia per spostarla di 10 px (Maiusc per 2
              px), doppio clic o Canc per rimuoverla.
            </p>
            {bends.length > 0 && (
              <ol className="sim-wire-bend-list">
                {bends.map((bend, index) => (
                  <li key={bend.id}>
                    <span>
                      <strong>Piega {index + 1}</strong>
                      <span className="muted">
                        {' '}
                        · {Math.round(bend.x)}, {Math.round(bend.y)}
                      </span>
                    </span>
                    <button
                      type="button"
                      className="secondary sim-bend-remove"
                      aria-label={`Rimuovi piega ${index + 1}`}
                      onClick={() => onRemoveWireBend(bend.id)}
                    >
                      Rimuovi
                    </button>
                  </li>
                ))}
              </ol>
            )}
            <div className="button-row sim-wire-bend-actions">
              <button
                type="button"
                className="secondary"
                onClick={onAddWireBend}
                disabled={bends.length >= 4}
                title={
                  bends.length >= 4 ? 'Massimo 4 pieghe per filo' : 'Aggiungi una piega'
                }
              >
                Aggiungi piega
              </button>
              <button
                type="button"
                className="secondary"
                onClick={onStraightenWire}
                disabled={bends.length === 0}
              >
                Raddrizza filo
              </button>
            </div>
          </div>

          <div className="sim-inspector-actions">
            <button type="button" className="secondary-danger" onClick={onDelete}>
              Elimina filo
            </button>
          </div>
        </div>
      </aside>
    );
  }

  if (!component) {
    return (
      <aside className="sim-inspector" aria-label="Proprietà widget">
        <div className="sim-inspector-header">
          <h3>Proprietà widget</h3>
        </div>
        <div className="sim-inspector-empty">
          <span className="sim-inspector-empty-icon" aria-hidden="true">
            ⚙
          </span>
          <p>Seleziona un widget nel circuito per modificarne colore, valore e nome.</p>
        </div>
      </aside>
    );
  }

  const props = componentProperties(component);
  const kindLabel = KIND_LABELS[component.kind];
  const isAutoLabel = autoDerivedLabel(component.kind, component.label);
  const fallbackLabel = defaultLabelForComponent(
    component.kind,
    props,
    component.hardware,
  );
  const definition = componentDefinition(
    component.kind,
    component.properties,
    component.hardware,
  );
  const portLabels = componentPorts(component).map((port) => port.label);

  function applyBreadboardSize(rowsValue: number, columnsValue: number) {
    if (!component || component.kind !== 'breadboard') {
      return;
    }
    const rows = clampBreadboardRows(rowsValue);
    const columns = clampBreadboardColumns(columnsValue);
    if (rows === breadboardRows && columns === breadboardColumns) {
      setRowsDraft(String(rows));
      setColumnsDraft(String(columns));
      return;
    }
    const nextPins = new Set(
      breadboardPinGroups(rows, columns).flatMap((group) => group.pins),
    );
    const wireIds = wires
      .filter((item) => {
        const endpointUses = (endpoint: { componentId: string; portId: string }) =>
          endpoint.componentId === component.id &&
          !nextPins.has(resolvePortId(component, endpoint.portId));
        return endpointUses(item.from) || endpointUses(item.to);
      })
      .map((item) => item.id);
    const removedCount =
      breadboardPinCount(breadboardRows, breadboardColumns) -
      breadboardPinCount(rows, columns);
    if (wireIds.length > 0) {
      setPendingResize({ rows, columns, wireIds, removedCount });
      return;
    }
    patchComponent({ rows, columns });
  }

  function confirmResize() {
    if (!pendingResize) {
      return;
    }
    if (!component) {
      return;
    }
    const next = updateWidgetProperties(component, {
      rows: pendingResize.rows,
      columns: pendingResize.columns,
    });
    onResizeBreadboard(next, pendingResize.wireIds);
    setPendingResize(null);
  }

  function patchComponent(patch: Partial<WidgetProperties> & { label?: string }) {
    if (!component) {
      return;
    }
    onUpdate(updateWidgetProperties(component, patch));
  }

  function commitResistance(raw: string) {
    setResistanceDraft(raw);
    const normalized = raw.replace(',', '.');
    const value = Number(normalized);
    if (normalized.trim() !== '' && Number.isFinite(value) && value > 0 && value <= 1000000) {
      patchComponent({ resistanceOhm: value });
    }
  }

  function resetProperties() {
    if (!component) {
      return;
    }
    const defaults = defaultWidgetProperties(component.kind);
    onUpdate({
      ...component,
      properties: defaults,
      label: defaultLabelForComponent(component.kind, defaults, component.hardware),
      pressed: component.kind === 'pushbutton' ? false : component.pressed,
    });
  }

  function renderColorOptions(
    legend: string,
    active: WidgetColor,
    options: Array<{ id: WidgetColor; label: string; swatch: string }>,
    onSelect: (color: WidgetColor) => void,
  ) {
    return (
      <fieldset className="sim-property-group">
        <legend>{legend}</legend>
        <div className="sim-swatch-grid">
          {options.map((option) => (
            <button
              key={option.id}
              type="button"
              className={`sim-swatch-option${active === option.id ? ' is-active' : ''}`}
              aria-pressed={active === option.id}
              onClick={() => onSelect(option.id)}
            >
              <PaletteSwatch color={option.swatch} />
              <span>{option.label}</span>
            </button>
          ))}
        </div>
      </fieldset>
    );
  }

  const widgetColorLabels = WIDGET_COLOR_OPTIONS.map((option) => ({
    id: option.id,
    label: option.label,
    swatch: option.on,
  }));

  return (
    <aside className="sim-inspector" aria-label="Proprietà widget">
      <div className="sim-inspector-header">
        <h3>Proprietà widget</h3>
        <span className="badge badge-neutral">Widget</span>
      </div>

      <div className={`sim-inspector-widget sim-inspector-${component.kind}`}>
        <div className="sim-inspector-title">
          <span
            className={`sim-palette-glyph sim-glyph-${component.kind}`}
            aria-hidden="true"
            style={
              component.kind === 'led' || component.kind === 'pushbutton'
                ? { background: widgetColorOption(props.color).on }
                : component.kind === 'breadboard'
                  ? { background: breadboardColorOption(props.breadboardColor).fill }
                  : undefined
            }
          />
          <div>
            <strong>{kindLabel}</strong>
            <span className="muted sim-inspector-subtitle">
              {component.kind === 'board'
                ? `${component.hardware || 'Board'} · modello dal template`
                : componentDisplayLabel(component)}
            </span>
          </div>
        </div>

        {component.kind === 'breadboard' && (
          <>
            <fieldset className="sim-property-group sim-breadboard-dimensions">
              <legend>Dimensione (R × C)</legend>
              <div className="sim-dimension-row">
                <label htmlFor="breadboard-rows">
                  Righe (R)
                  <input
                    id="breadboard-rows"
                    type="number"
                    min={2}
                    max={10}
                    step={1}
                    value={rowsDraft}
                    onChange={(event) => {
                      const raw = event.target.value;
                      setRowsDraft(raw);
                      const parsed = Number(raw);
                      if (raw.trim() !== '' && Number.isFinite(parsed)) {
                        applyBreadboardSize(parsed, breadboardColumns);
                      }
                    }}
                    onBlur={() => setRowsDraft(String(breadboardRows))}
                  />
                </label>
                <span className="sim-dimension-times" aria-hidden="true">
                  ×
                </span>
                <label htmlFor="breadboard-columns">
                  Colonne (C)
                  <input
                    id="breadboard-columns"
                    type="number"
                    min={5}
                    max={63}
                    step={1}
                    value={columnsDraft}
                    onChange={(event) => {
                      const raw = event.target.value;
                      setColumnsDraft(raw);
                      const parsed = Number(raw);
                      if (raw.trim() !== '' && Number.isFinite(parsed)) {
                        applyBreadboardSize(breadboardRows, parsed);
                      }
                    }}
                    onBlur={() => setColumnsDraft(String(breadboardColumns))}
                  />
                </label>
              </div>
              <div className="sim-preset-row" role="group" aria-label="Dimensioni breadboard comuni">
                {[
                  { rows: 10, columns: 17 },
                  { rows: 10, columns: 30 },
                  { rows: 10, columns: 63 },
                ].map((preset) => (
                  <button
                    key={`${preset.rows}x${preset.columns}`}
                    type="button"
                    className={`secondary sim-preset-button${
                      breadboardRows === preset.rows &&
                      breadboardColumns === preset.columns
                        ? ' is-active'
                        : ''
                    }`}
                    aria-pressed={
                      breadboardRows === preset.rows &&
                      breadboardColumns === preset.columns
                    }
                    onClick={() => applyBreadboardSize(preset.rows, preset.columns)}
                  >
                    {preset.rows} × {preset.columns}
                  </button>
                ))}
              </div>
              <p className="sim-property-help">
                Dimensione {breadboardRows} × {breadboardColumns} ·{' '}
                {breadboardPinCount(breadboardRows, breadboardColumns)} punti:{' '}
                {breadboardRows * breadboardColumns} fori segnale + 100 fori binari (25 per
                ciascuno dei 4 binari). Tutti i fori sono pin collegabili.
              </p>
              {pendingResize && (
                <div className="sim-resize-warning" role="alert">
                  <p>
                    Ridimensionare la breadboard a {pendingResize.rows} ×{' '}
                    {pendingResize.columns}? {pendingResize.wireIds.length}{' '}
                    {pendingResize.wireIds.length === 1
                      ? 'collegamento verrà eliminato'
                      : 'collegamenti verranno eliminati'}{' '}
                    perché usa fori rimossi.
                  </p>
                  <div className="button-row">
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => {
                        setPendingResize(null);
                        setRowsDraft(String(breadboardRows));
                        setColumnsDraft(String(breadboardColumns));
                      }}
                    >
                      Annulla
                    </button>
                    <button
                      type="button"
                      className="secondary-danger"
                      onClick={confirmResize}
                    >
                      Ridimensiona
                    </button>
                  </div>
                </div>
              )}
            </fieldset>
            <div className="sim-property-field">
              <label htmlFor="breadboard-orientation">Orientamento</label>
              <select
                id="breadboard-orientation"
                value={props.orientation || 'horizontal'}
                onChange={(event) =>
                  patchComponent({
                    orientation:
                      event.target.value === 'vertical' ? 'vertical' : 'horizontal',
                  })
                }
              >
                <option value="horizontal">Orizzontale</option>
                <option value="vertical">Verticale</option>
              </select>
            </div>
            <div className="sim-property-field">
              <ToggleSwitch
                id="breadboard-show-labels"
                checked={props.showLabels !== false}
                onChange={(checked) => patchComponent({ showLabels: checked })}
                activeLabel="Etichette visibili"
                inactiveLabel="Etichette nascoste"
                ariaLabel="Mostra etichette breadboard"
              />
            </div>
          </>
        )}

        <div className="sim-property-field">
          <label htmlFor="widget-label">Nome widget</label>
          <input
            id="widget-label"
            type="text"
            value={component.label || ''}
            placeholder={fallbackLabel}
            maxLength={32}
            onChange={(event) => patchComponent({ label: event.target.value })}
          />
          {!isAutoLabel && (
            <p className="sim-property-help">
              Nome personalizzato. Svuota il campo per tornare al nome automatico.
            </p>
          )}
        </div>

        <section className="sim-property-section" aria-label="Proprietà generali">
          <h4>Tutte le proprietà</h4>
          <dl className="sim-property-meta">
            <div>
              <dt>Tipo</dt>
              <dd>{kindLabel}</dd>
            </div>
            <div>
              <dt>Identificativo</dt>
              <dd>
                <code>{component.id}</code>
              </dd>
            </div>
            <div>
              <dt>Posizione</dt>
              <dd>
                X {Math.round(component.x)} px · Y {Math.round(component.y)} px
              </dd>
            </div>
            <div>
              <dt>Dimensioni</dt>
              <dd>
                {definition.width} × {definition.height} px
              </dd>
            </div>
            <div>
              <dt>Rotazione</dt>
              <dd>{component.rotation}°</dd>
            </div>
            {component.kind === 'board' && (
              <div>
                <dt>Scheda</dt>
                <dd>{component.hardware || 'Board'} · modello dal template firmware</dd>
              </div>
            )}
            <div>
              <dt>Pin</dt>
              <dd>
                {component.kind === 'breadboard'
                  ? `${breadboardPinCount(breadboardRows, breadboardColumns)} fori collegabili`
                  : component.kind === 'board' && (component.hardware || '').toUpperCase() === 'ESP8266'
                    ? '30 piedini · 2 file da 15'
                    : portLabels.join(', ') || '—'}
              </dd>
            </div>
            {component.kind !== 'breadboard' && component.kind !== 'board' && (
              <div>
                <dt>Montaggio</dt>
                <dd>
                  {mount
                    ? `Innestato su breadboard · fori ${mount.placements
                        .map((placement) => placement.holeId)
                        .join(', ')}`
                    : 'Non innestato sulla breadboard'}
                </dd>
              </div>
            )}
            {component.kind === 'pushbutton' && (
              <div>
                <dt>Stato</dt>
                <dd>{component.pressed ? 'Premuto' : 'A riposo'}</dd>
              </div>
            )}
          </dl>
        </section>

        {mount && (
          <section className="sim-property-section" aria-label="Innesto breadboard">
            <p className="sim-property-help">
              Il componente è fisicamente innestato nella breadboard e si sposta con essa.
            </p>
            <button type="button" className="secondary" onClick={onUnseat}>
              Sgancia dalla breadboard
            </button>
          </section>
        )}

        {component.kind === 'breadboard' && (
          <details className="sim-pin-groups">
            <summary>
              Pin esposti · {breadboardPinCount(breadboardRows, breadboardColumns)}
            </summary>
            <div className="sim-pin-group-list">
              {breadboardPinGroups(breadboardRows, breadboardColumns).map((group) => (
                <div key={group.id} className="sim-pin-group">
                  <strong>
                    {group.label} <span className="muted">· {group.pins.length}</span>
                  </strong>
                  <div className="sim-pin-chip-row">
                    {group.pins.map((pin) => (
                      <span key={pin} className="sim-pin-chip">
                        {pin}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </details>
        )}

        {component.kind === 'board' && (
          <div className="sim-pin-groups sim-board-pins">
            <strong>
              Pin esposti · {componentPorts(component).length}
            </strong>
            {(component.hardware || '').toUpperCase() === 'ESP8266' && (
              <p className="sim-property-help">
                30 piedini · 2 file da 15 · alimentazione, segnali, flash/SD, USB seriale.
              </p>
            )}
            <div className="sim-pin-chip-row sim-pin-chip-scroll">
              {(component.hardware || '').toUpperCase() === 'ESP8266'
                ? ESP8266_PINS.map((pin) => (
                    <span key={pin.key} className="sim-pin-chip">
                      {pin.key} <span className="muted">{pin.alias}</span>
                    </span>
                  ))
                : componentPorts(component).map((port) => (
                    <span key={port.portId} className="sim-pin-chip">
                      {port.label}
                    </span>
                  ))}
            </div>
          </div>
        )}

        {component.kind === 'led' && (
          <fieldset className="sim-property-group">
            <legend>Colore LED</legend>
            <div className="sim-swatch-grid">
              {WIDGET_COLOR_OPTIONS.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={`sim-swatch-option${props.color === option.id ? ' is-active' : ''}`}
                  aria-pressed={props.color === option.id}
                  onClick={() => patchComponent({ color: option.id })}
                >
                  <PaletteSwatch color={option.on} />
                  <span>{option.label}</span>
                </button>
              ))}
            </div>
            <p className="sim-property-help">
              Il colore viene usato dal widget LED quando il circuito lo accende.
            </p>
          </fieldset>
        )}

        {component.kind === 'resistor' && (
          <div className="sim-property-field">
            <label htmlFor="widget-resistance">Valore resistenza (Ω)</label>
            <input
              id="widget-resistance"
              type="text"
              inputMode="decimal"
              value={resistanceDraft}
              onChange={(event) => commitResistance(event.target.value)}
              onBlur={() => {
                if (resistance <= 0) {
                  setResistanceDraft('220');
                } else {
                  setResistanceDraft(String(resistance));
                }
              }}
            />
            <div className="sim-preset-row" role="group" aria-label="Valori resistenza comuni">
              {RESISTOR_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className={`secondary sim-preset-button${resistance === preset ? ' is-active' : ''}`}
                  aria-pressed={resistance === preset}
                  onClick={() => commitResistance(String(preset))}
                >
                  {formatResistance(preset)}
                </button>
              ))}
            </div>
            <p className="sim-property-help">
              Valore in ohm maggiore di 0 (massimo 1.000.000 Ω). La resistenza limita la corrente
              del LED.
            </p>
            <div
              className="sim-resistor-code"
              aria-label={`Bande colore resistenza ${formatResistance(resistance)}: ${resistorBands.map((band) => band.name).join(', ')}`}
            >
              <span className="muted">Bande colore (4 bande, ±5%):</span>
              <div className="sim-resistor-code-chips">
                {resistorBands.map((band, index) => (
                  <span key={`${band.role}-${index}`} className="sim-resistor-code-chip">
                    <span
                      className="sim-resistor-code-dot"
                      style={{ background: band.color }}
                      aria-hidden="true"
                    />
                    {band.name}
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}

        {component.kind === 'pushbutton' && (
          <>
            {renderColorOptions('Colore capsula', props.color || 'red', widgetColorLabels, (color) =>
              patchComponent({ color }),
            )}
            <fieldset className="sim-property-group">
              <legend>Tipo contatto</legend>
              <div className="sim-segmented">
                {(
                  [
                    { id: 'NO', label: 'NA', description: 'Normalmente aperto' },
                    { id: 'NC', label: 'NC', description: 'Normalmente chiuso' },
                  ] as Array<{ id: ContactType; label: string; description: string }>
                ).map((option) => (
                  <button
                    key={option.id}
                    type="button"
                    className={`secondary sim-segmented-button${(props.contactType || 'NO') === option.id ? ' is-active' : ''}`}
                    aria-pressed={(props.contactType || 'NO') === option.id}
                    aria-label={`${option.label}: ${option.description}`}
                    onClick={() => patchComponent({ contactType: option.id })}
                  >
                    {option.label}
                  </button>
                ))}
              </div>
              <p className="sim-property-help">
                NA: chiude il contatto quando premuto. NC: resta chiuso a riposo e si apre
                premendo.
              </p>
            </fieldset>
          </>
        )}

        {component.kind === 'power' && (
          <fieldset className="sim-property-group">
            <legend>Tensione</legend>
            <div className="sim-segmented">
              {VOLTAGE_OPTIONS.map((voltage) => (
                <button
                  key={voltage}
                  type="button"
                  className={`secondary sim-segmented-button${(props.voltage || 3.3) === voltage ? ' is-active' : ''}`}
                  aria-pressed={(props.voltage || 3.3) === voltage}
                  onClick={() => patchComponent({ voltage })}
                >
                  {formatVoltage(voltage)}
                </button>
              ))}
            </div>
            <p className="sim-property-help">
              Tensione del generatore DC mostrata dal widget e usata nella simulazione del
              circuito.
            </p>
          </fieldset>
        )}

        {component.kind === 'breadboard' && (
          <fieldset className="sim-property-group">
            <legend>Colore breadboard</legend>
            <div className="sim-swatch-grid">
              {BREADBOARD_COLOR_OPTIONS.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={`sim-swatch-option${(props.breadboardColor || 'white') === option.id ? ' is-active' : ''}`}
                  aria-pressed={(props.breadboardColor || 'white') === option.id}
                  onClick={() => patchComponent({ breadboardColor: option.id })}
                >
                  <PaletteSwatch color={option.fill} />
                  <span>{option.label}</span>
                </button>
              ))}
            </div>
            <p className="sim-property-help">
              Colore del corpo della breadboard; le connessioni delle strisce restano invariate.
            </p>
          </fieldset>
        )}

        {component.kind === 'board' && (
          <fieldset className="sim-property-group">
            <legend>Colore scheda</legend>
            <div className="sim-swatch-grid">
              {BOARD_COLOR_OPTIONS.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={`sim-swatch-option${(props.boardColor || 'blue') === option.id ? ' is-active' : ''}`}
                  aria-pressed={(props.boardColor || 'blue') === option.id}
                  onClick={() => patchComponent({ boardColor: option.id })}
                >
                  <PaletteSwatch color={option.fill} />
                  <span>{option.label}</span>
                </button>
              ))}
            </div>
            <p className="sim-property-help">
              Il modello della board si sceglie dal template firmware in alto; qui personalizzi
              l&apos;aspetto del widget.
            </p>
          </fieldset>
        )}

        <div className="sim-inspector-actions">
          <div className="button-row">
            <button type="button" className="secondary" onClick={onRotate}>
              Ruota 90°
            </button>
            <button type="button" className="secondary-danger" onClick={onDelete}>
              Elimina widget
            </button>
          </div>
          <button type="button" className="secondary sim-reset-widget" onClick={resetProperties}>
            Ripristina proprietà
          </button>
        </div>
      </div>
    </aside>
  );
}
