import { useEffect, useState } from 'react';
import {
  BOARD_COLOR_OPTIONS,
  BREADBOARD_COLOR_OPTIONS,
  RESISTOR_PRESETS,
  VOLTAGE_OPTIONS,
  WIDGET_COLOR_OPTIONS,
  WIRE_COLOR_OPTIONS,
  autoDerivedLabel,
  breadboardColorOption,
  componentDefinition,
  componentDisplayLabel,
  componentPorts,
  componentProperties,
  defaultLabelForComponent,
  defaultWidgetProperties,
  formatResistance,
  formatVoltage,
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
  onUpdate: (next: CircuitComponent) => void;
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
  onUpdate,
  onUpdateWire,
  onAddWireBend,
  onRemoveWireBend,
  onStraightenWire,
  onRotate,
  onDelete,
}: WidgetInspectorProps) {
  const [resistanceDraft, setResistanceDraft] = useState('220');

  const componentId = component?.id;
  const resistance = component ? componentProperties(component).resistanceOhm || 220 : 220;

  useEffect(() => {
    setResistanceDraft(String(resistance));
  }, [componentId, resistance]);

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
              <button type="button" className="secondary" onClick={onAddWireBend}>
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
  const definition = componentDefinition(component.kind);
  const portLabels = componentPorts(component).map((port) => port.label);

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
              <dd>{portLabels.join(', ') || '—'}</dd>
            </div>
            {component.kind === 'pushbutton' && (
              <div>
                <dt>Stato</dt>
                <dd>{component.pressed ? 'Premuto' : 'A riposo'}</dd>
              </div>
            )}
          </dl>
        </section>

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
