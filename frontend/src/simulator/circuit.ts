import { hardwareLabel } from '../lib/format';
import type {
  BoardColor,
  BreadboardColor,
  BreadboardHole,
  CircuitComponent,
  ComponentPinRef,
  CircuitState,
  CircuitWire,
  ComponentKind,
  SimulatorProject,
  SimulatorTemplate,
  WidgetColor,
  WidgetProperties,
  WireBend,
  WireEndpoint,
} from './types';

export interface PortDefinition {
  x: number;
  y: number;
  label: string;
  title?: string;
}

export interface ComponentDefinition {
  width: number;
  height: number;
  ports: Record<string, PortDefinition>;
}

export interface PaletteItem {
  key: string;
  kind: ComponentKind;
  label: string;
  description: string;
  propertyHint: string;
  hardware?: string;
}

export interface PositionedPort extends PortDefinition {
  componentId: string;
  portId: string;
  x: number;
  y: number;
}

export interface SimulationState {
  powered: boolean;
  shortCircuit: boolean;
  litLeds: Record<string, boolean>;
  warnings: string[];
}

export interface WireColorOption {
  color: string;
  label: string;
}

export const WIRE_COLOR_OPTIONS: WireColorOption[] = [
  { color: '#0b5cad', label: 'Blu' },
  { color: '#dc2626', label: 'Rosso' },
  { color: '#16a34a', label: 'Verde' },
  { color: '#f59e0b', label: 'Giallo' },
  { color: '#7c3aed', label: 'Viola' },
  { color: '#0891b2', label: 'Azzurro' },
];

const WIRE_COLORS = WIRE_COLOR_OPTIONS.map((option) => option.color);

export function wireColorLabel(color: string): string {
  return WIRE_COLOR_OPTIONS.find((option) => option.color === color)?.label || 'Personalizzato';
}

export interface WidgetColorOption {
  id: WidgetColor;
  label: string;
  on: string;
  off: string;
  glow: string;
  stroke: string;
  buttonOn: string;
  buttonOff: string;
  buttonRing: string;
}

export const WIDGET_COLOR_OPTIONS: WidgetColorOption[] = [
  {
    id: 'red',
    label: 'Rosso',
    on: '#ef4444',
    off: '#fecaca',
    glow: '#f87171',
    stroke: '#b91c1c',
    buttonOn: '#ef4444',
    buttonOff: '#f87171',
    buttonRing: '#fecaca',
  },
  {
    id: 'green',
    label: 'Verde',
    on: '#22c55e',
    off: '#bbf7d0',
    glow: '#4ade80',
    stroke: '#15803d',
    buttonOn: '#22c55e',
    buttonOff: '#4ade80',
    buttonRing: '#dcfce7',
  },
  {
    id: 'blue',
    label: 'Blu',
    on: '#3b82f6',
    off: '#bfdbfe',
    glow: '#60a5fa',
    stroke: '#1d4ed8',
    buttonOn: '#3b82f6',
    buttonOff: '#60a5fa',
    buttonRing: '#dbeafe',
  },
  {
    id: 'yellow',
    label: 'Giallo',
    on: '#facc15',
    off: '#fef08a',
    glow: '#fde047',
    stroke: '#a16207',
    buttonOn: '#facc15',
    buttonOff: '#fde047',
    buttonRing: '#fef9c3',
  },
  {
    id: 'white',
    label: 'Bianco',
    on: '#fefce8',
    off: '#e5e7eb',
    glow: '#fef9c3',
    stroke: '#94a3b8',
    buttonOn: '#f8fafc',
    buttonOff: '#cbd5e1',
    buttonRing: '#ffffff',
  },
];

export interface BreadboardColorOption {
  id: BreadboardColor;
  label: string;
  fill: string;
  stroke: string;
  divider: string;
  text: string;
}

export const BREADBOARD_COLOR_OPTIONS: BreadboardColorOption[] = [
  {
    id: 'white',
    label: 'Bianca',
    fill: '#f7f3e8',
    stroke: '#c4b393',
    divider: '#d5c7ab',
    text: '#334155',
  },
  {
    id: 'black',
    label: 'Nera',
    fill: '#1f2937',
    stroke: '#0f172a',
    divider: '#475569',
    text: '#e2e8f0',
  },
  {
    id: 'blue',
    label: 'Blu',
    fill: '#1e3a8a',
    stroke: '#172554',
    divider: '#3b82f6',
    text: '#eff6ff',
  },
];

export interface BoardColorOption {
  id: BoardColor;
  label: string;
  fill: string;
  stroke: string;
}

export const BOARD_COLOR_OPTIONS: BoardColorOption[] = [
  { id: 'blue', label: 'Blu classico', fill: '#123c69', stroke: '#0b2545' },
  { id: 'green', label: 'Verde', fill: '#166534', stroke: '#14532d' },
  { id: 'black', label: 'Nero', fill: '#1f2937', stroke: '#0f172a' },
];

export const RESISTOR_PRESETS = [220, 330, 1000, 10000];
export const VOLTAGE_OPTIONS = [3.3, 5];

export function widgetColorOption(color: WidgetColor | undefined): WidgetColorOption {
  return WIDGET_COLOR_OPTIONS.find((item) => item.id === color) || WIDGET_COLOR_OPTIONS[0];
}

export function breadboardColorOption(
  color: BreadboardColor | undefined,
): BreadboardColorOption {
  return (
    BREADBOARD_COLOR_OPTIONS.find((item) => item.id === color) ||
    BREADBOARD_COLOR_OPTIONS[0]
  );
}

export function boardColorOption(color: BoardColor | undefined): BoardColorOption {
  return BOARD_COLOR_OPTIONS.find((item) => item.id === color) || BOARD_COLOR_OPTIONS[0];
}

export function defaultWidgetProperties(kind: ComponentKind): WidgetProperties {
  switch (kind) {
    case 'board':
      return { boardColor: 'blue' };
    case 'led':
      return { color: 'red' };
    case 'pushbutton':
      return { color: 'red', contactType: 'NO' };
    case 'breadboard':
      return {
        breadboardColor: 'white',
        rows: 10,
        columns: 30,
        orientation: 'horizontal',
        showLabels: true,
      };
    case 'resistor':
      return { resistanceOhm: 220 };
    case 'power':
      return { voltage: 3.3 };
    default:
      return {};
  }
}

export function componentProperties(component: CircuitComponent): WidgetProperties {
  const merged = { ...defaultWidgetProperties(component.kind), ...component.properties };
  if (component.kind === 'breadboard') {
    merged.rows = clampBreadboardRows(merged.rows ?? 10);
    merged.columns = clampBreadboardColumns(merged.columns ?? 30);
    merged.orientation =
      merged.orientation === 'vertical' ? 'vertical' : 'horizontal';
    merged.showLabels = merged.showLabels !== false;
  }
  return merged;
}

export function normalizeResistance(component: CircuitComponent): number {
  const value = componentProperties(component).resistanceOhm;
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : 0;
}

export function formatResistance(ohms: number): string {
  if (ohms >= 1000 && ohms % 1000 === 0) {
    return `${ohms / 1000} kΩ`;
  }
  return `${ohms} Ω`;
}

export interface ResistorBand {
  role: 'first' | 'second' | 'multiplier' | 'tolerance';
  name: string;
  color: string;
}

const RESISTOR_DIGIT_BANDS: ResistorBand[] = [
  { role: 'first', name: 'nero', color: '#111827' },
  { role: 'first', name: 'marrone', color: '#7c4a21' },
  { role: 'first', name: 'rosso', color: '#dc2626' },
  { role: 'first', name: 'arancione', color: '#ea580c' },
  { role: 'first', name: 'giallo', color: '#facc15' },
  { role: 'first', name: 'verde', color: '#16a34a' },
  { role: 'first', name: 'blu', color: '#2563eb' },
  { role: 'first', name: 'viola', color: '#7c3aed' },
  { role: 'first', name: 'grigio', color: '#6b7280' },
  { role: 'first', name: 'bianco', color: '#f8fafc' },
];

function digitBand(digit: number, role: ResistorBand['role']): ResistorBand {
  const style = RESISTOR_DIGIT_BANDS[Math.max(0, Math.min(9, digit))];
  return { role, name: style.name, color: style.color };
}

function multiplierBand(exponent: number): ResistorBand {
  if (exponent === -1) {
    return { role: 'multiplier', name: 'oro', color: '#d4a017' };
  }
  if (exponent === -2) {
    return { role: 'multiplier', name: 'argento', color: '#cbd5e1' };
  }
  return digitBand(exponent, 'multiplier');
}

/**
 * Four-band colour code for an axial carbon-film resistor (±5%, gold).
 * Examples: 220 Ω -> rosso rosso marrone oro; 1 kΩ -> marrone nero rosso oro.
 */
export function resistorColorBands(ohms: number): ResistorBand[] {
  const value = Number.isFinite(ohms) && ohms > 0 ? ohms : 220;
  const magnitude = Math.floor(Math.log10(value));
  let exponent = magnitude - 1;
  let digits = Math.round(value / 10 ** exponent);
  if (digits >= 100) {
    digits = Math.round(digits / 10);
    exponent += 1;
  } else if (digits < 10) {
    exponent -= 1;
    digits = Math.round(value / 10 ** exponent);
  }
  const first = Math.floor(digits / 10) % 10;
  const second = digits % 10;
  return [
    digitBand(first, 'first'),
    digitBand(second, 'second'),
    multiplierBand(exponent),
    { role: 'tolerance', name: 'oro', color: '#d4a017' },
  ];
}

export function formatVoltage(voltage: number): string {
  return `${voltage} V`;
}

export function componentDisplayLabel(component: CircuitComponent): string {
  const label = component.label?.trim();
  if (label) {
    return label;
  }
  switch (component.kind) {
    case 'board':
      return component.hardware ? hardwareLabel(component.hardware) : 'Board';
    case 'breadboard':
      return 'Breadboard';
    case 'led':
      return 'LED';
    case 'resistor':
      return formatResistance(normalizeResistance(component) || 220);
    case 'pushbutton':
      return 'Pulsante';
    case 'power':
      return formatVoltage(componentProperties(component).voltage || 3.3);
  }
}

export const DEFAULT_BOARD_HARDWARE = ['ESP8266', 'RPI_PICO', 'ESP32_C3'];
export const WORLD_WIDTH = 1200;
export const WORLD_HEIGHT = 760;

export const BREADBOARD_ROW_LETTERS = 'ABCDEFGHIJ';
export const BREADBOARD_RAIL_HOLES = 25;
export const BREADBOARD_MIN_ROWS = 2;
export const BREADBOARD_MAX_ROWS = 10;
export const BREADBOARD_MIN_COLUMNS = 5;
export const BREADBOARD_MAX_COLUMNS = 63;
export const BREADBOARD_PRESETS = [
  { rows: 10, columns: 17 },
  { rows: 10, columns: 30 },
  { rows: 10, columns: 63 },
] as const;

export function clampBreadboardRows(value: number): number {
  if (!Number.isFinite(value)) {
    return 10;
  }
  return Math.max(BREADBOARD_MIN_ROWS, Math.min(BREADBOARD_MAX_ROWS, Math.round(value)));
}

export function clampBreadboardColumns(value: number): number {
  if (!Number.isFinite(value)) {
    return 30;
  }
  return Math.max(
    BREADBOARD_MIN_COLUMNS,
    Math.min(BREADBOARD_MAX_COLUMNS, Math.round(value)),
  );
}

export function breadboardPinCount(rows: number, columns: number): number {
  return rows * columns + 4 * BREADBOARD_RAIL_HOLES;
}

export function breadboardPinGroups(
  rows: number,
  columns: number,
): Array<{ id: string; label: string; pins: string[] }> {
  const groups: Array<{ id: string; label: string; pins: string[] }> = [];
  for (let rowIndex = 0; rowIndex < rows; rowIndex += 1) {
    const letter = BREADBOARD_ROW_LETTERS[rowIndex];
    const pins: string[] = [];
    for (let column = 1; column <= columns; column += 1) {
      pins.push(`${letter}${column}`);
    }
    groups.push({ id: `row-${letter}`, label: `Segnale ${letter}`, pins });
  }
  const railLabels: Array<[string, string]> = [
    ['T+', 'Binario alto +'],
    ['T-', 'Binario alto -'],
    ['B+', 'Binario basso +'],
    ['B-', 'Binario basso -'],
  ];
  for (const [prefix, label] of railLabels) {
    groups.push({
      id: `rail-${prefix}`,
      label,
      pins: Array.from({ length: BREADBOARD_RAIL_HOLES }, (_, index) => `${prefix}${index + 1}`),
    });
  }
  return groups;
}

export function breadboardBaseGeometry(
  rowsInput: number,
  columnsInput: number,
): ComponentDefinition & { rows: number; columns: number } {
  const rows = clampBreadboardRows(rowsInput);
  const columns = clampBreadboardColumns(columnsInput);
  const width = Math.max(240, 68 + Math.max(1, columns - 1) * 15);
  const topRows = Math.ceil(rows / 2);
  const bottomRows = rows - topRows;
  const topStart = 58;
  const pitch = 14;
  const bottomStart = topStart + topRows * pitch + 10;
  const lastY = bottomStart + Math.max(0, bottomRows - 1) * pitch;
  const height = lastY + 48;
  const ports: Record<string, PortDefinition> = {};
  const columnX = (column: number) =>
    columns <= 1 ? width / 2 : 34 + ((column - 1) * (width - 68)) / (columns - 1);
  for (let rowIndex = 0; rowIndex < rows; rowIndex += 1) {
    const letter = BREADBOARD_ROW_LETTERS[rowIndex];
    const y =
      rowIndex < topRows
        ? topStart + rowIndex * pitch
        : bottomStart + (rowIndex - topRows) * pitch;
    for (let column = 1; column <= columns; column += 1) {
      const key = `${letter}${column}`;
      ports[key] = {
        x: columnX(column),
        y,
        label: key,
        title: `Foro ${key}`,
      };
    }
  }
  const railY: Record<string, number> = {
    'T+': 16,
    'T-': 29,
    'B+': height - 34,
    'B-': height - 21,
  };
  const railNames: Record<string, string> = {
    'T+': 'Binario alto +',
    'T-': 'Binario alto -',
    'B+': 'Binario basso +',
    'B-': 'Binario basso -',
  };
  for (const prefix of ['T+', 'T-', 'B+', 'B-']) {
    for (let index = 0; index < BREADBOARD_RAIL_HOLES; index += 1) {
      ports[`${prefix}${index + 1}`] = {
        x: 20 + (index * (width - 40)) / (BREADBOARD_RAIL_HOLES - 1),
        y: railY[prefix],
        label: `${prefix}${index + 1}`,
        title: `${railNames[prefix]} · foro ${index + 1}`,
      };
    }
  }
  return { width, height, ports, rows, columns };
}

export function breadboardGeometry(properties: WidgetProperties): ComponentDefinition {
  const rows = clampBreadboardRows(properties.rows ?? 10);
  const columns = clampBreadboardColumns(properties.columns ?? 30);
  const base = breadboardBaseGeometry(rows, columns);
  if ((properties.orientation || 'horizontal') !== 'vertical') {
    return { width: base.width, height: base.height, ports: base.ports };
  }
  const ports: Record<string, PortDefinition> = {};
  for (const [key, port] of Object.entries(base.ports)) {
    ports[key] = {
      ...port,
      x: base.height - port.y,
      y: port.x,
    };
  }
  return { width: base.height, height: base.width, ports };
}

export const MOUNTABLE_COMPONENT_KINDS: ReadonlySet<ComponentKind> = new Set([
  'led',
  'resistor',
  'pushbutton',
  'power',
]);

export function isMountableComponentKind(kind: ComponentKind): boolean {
  return MOUNTABLE_COMPONENT_KINDS.has(kind);
}

function basicOccupant(value: unknown): ComponentPinRef | null {
  if (!value || typeof value !== 'object') {
    return null;
  }
  const record = value as Record<string, unknown>;
  if (
    typeof record.componentId !== 'string' ||
    !record.componentId ||
    typeof record.portId !== 'string' ||
    !record.portId
  ) {
    return null;
  }
  return { componentId: record.componentId, portId: record.portId };
}

/**
 * Materialize the complete physical hole collection owned by a breadboard.
 * Stable hole ids equal the existing breadboard port keys (A1..J30, T+1..),
 * so wire endpoints keep working. Occupants are preserved by hole id.
 */
export function materializeBreadboardHoles(
  properties: WidgetProperties,
  existingHoles?: BreadboardHole[],
): BreadboardHole[] {
  const rows = clampBreadboardRows(properties.rows ?? 10);
  const columns = clampBreadboardColumns(properties.columns ?? 30);
  const existing = new Map<string, ComponentPinRef | null>();
  for (const hole of Array.isArray(existingHoles) ? existingHoles : []) {
    if (!hole || typeof hole !== 'object' || typeof hole.id !== 'string') {
      continue;
    }
    existing.set(hole.id.toUpperCase(), basicOccupant(hole.occupant));
  }
  const holes: BreadboardHole[] = [];
  for (let rowIndex = 0; rowIndex < rows; rowIndex += 1) {
    const letter = BREADBOARD_ROW_LETTERS[rowIndex];
    for (let column = 1; column <= columns; column += 1) {
      const id = `${letter}${column}`;
      holes.push({
        id,
        area: 'terminal',
        row: rowIndex + 1,
        column,
        occupant: existing.get(id) ?? null,
      });
    }
  }
  for (const rail of ['T+', 'T-', 'B+', 'B-']) {
    for (let index = 1; index <= BREADBOARD_RAIL_HOLES; index += 1) {
      const id = `${rail}${index}`;
      holes.push({
        id,
        area: 'rail',
        rail,
        index,
        occupant: existing.get(id) ?? null,
      });
    }
  }
  return holes;
}

/** Complete, inspectable hole collection for one breadboard component. */
export function breadboardHoles(component: CircuitComponent): BreadboardHole[] {
  if (component.kind !== 'breadboard') {
    return [];
  }
  return materializeBreadboardHoles(componentProperties(component), component.holes);
}

export function holeById(
  breadboard: CircuitComponent,
  holeId: string,
): BreadboardHole | null {
  if (breadboard.kind !== 'breadboard') {
    return null;
  }
  const canonical = holeId.toUpperCase();
  return breadboardHoles(breadboard).find((hole) => hole.id === canonical) || null;
}

/** Distinct existing mountable components referenced by occupied holes. */
export function mountedComponentIds(breadboard: CircuitComponent): string[] {
  if (breadboard.kind !== 'breadboard') {
    return [];
  }
  const ids: string[] = [];
  for (const hole of breadboardHoles(breadboard)) {
    const occupant = hole.occupant;
    if (!occupant || ids.includes(occupant.componentId)) {
      continue;
    }
    ids.push(occupant.componentId);
  }
  return ids;
}

export interface ComponentMount {
  breadboardId: string;
  componentId: string;
  placements: Array<{ portId: string; holeId: string }>;
}

/** Derive a component's mount by querying hole occupants; never persisted on the component. */
export function componentMount(
  components: CircuitComponent[],
  componentId: string,
): ComponentMount | null {
  for (const component of components) {
    if (component.kind !== 'breadboard') {
      continue;
    }
    const placements: Array<{ portId: string; holeId: string }> = [];
    for (const hole of breadboardHoles(component)) {
      if (hole.occupant?.componentId === componentId) {
        placements.push({ portId: hole.occupant.portId, holeId: hole.id });
      }
    }
    if (placements.length > 0) {
      return { breadboardId: component.id, componentId, placements };
    }
  }
  return null;
}

export interface HolePlacement {
  portId: string;
  holeId: string;
}

export interface SeatComponentResult {
  components: CircuitComponent[];
  error: string | null;
}

/**
 * Atomically seat a component's pins in free holes of one breadboard. On any
 * validation error the original components array is returned unchanged.
 */
export function seatComponent(
  components: CircuitComponent[],
  componentId: string,
  breadboardId: string,
  placements: HolePlacement[],
): SeatComponentResult {
  const component = components.find((item) => item.id === componentId);
  if (!component) {
    return { components, error: `Componente \`${componentId}\` non trovato.` };
  }
  if (!isMountableComponentKind(component.kind)) {
    return {
      components,
      error: `Il componente \`${componentId}\` (${component.kind}) non può essere innestato in un foro.`,
    };
  }
  const breadboard = components.find((item) => item.id === breadboardId);
  if (!breadboard || breadboard.kind !== 'breadboard') {
    return {
      components,
      error: `Breadboard \`${breadboardId}\` non trovata.`,
    };
  }
  if (!Array.isArray(placements) || placements.length === 0) {
    return {
      components,
      error: 'Serve almeno un posizionamento pin-foro per innestare il componente.',
    };
  }
  const boardHoles = breadboardHoles(breadboard);
  const holesById = new Map(boardHoles.map((hole) => [hole.id, hole]));
  const validPins = new Set(
    Object.keys(
      componentDefinition(component.kind, component.properties, component.hardware).ports,
    ),
  );
  const occupiedByOthers = new Map<string, string>();
  for (const otherBoard of components) {
    if (otherBoard.kind !== 'breadboard') {
      continue;
    }
    for (const hole of breadboardHoles(otherBoard)) {
      if (
        hole.occupant &&
        hole.occupant.componentId !== componentId
      ) {
        occupiedByOthers.set(
          `${otherBoard.id}:${hole.id}`,
          hole.occupant.componentId,
        );
      }
    }
  }
  const seenPorts = new Set<string>();
  const seenHoles = new Set<string>();
  const normalizedPlacements: HolePlacement[] = [];
  for (const placement of placements) {
    const portId = typeof placement.portId === 'string' ? placement.portId : '';
    const holeId =
      typeof placement.holeId === 'string' ? placement.holeId.toUpperCase() : '';
    if (!validPins.has(portId)) {
      return {
        components,
        error: `Pin \`${portId || '?'}\` inesistente sul componente \`${componentId}\`.`,
      };
    }
    if (!holesById.has(holeId)) {
      return {
        components,
        error: `Foro \`${holeId || '?'}\` inesistente sulla breadboard \`${breadboardId}\`.`,
      };
    }
    if (seenPorts.has(portId)) {
      return {
        components,
        error: `Pin \`${portId}\` assegnato più di una volta.`,
      };
    }
    if (seenHoles.has(holeId)) {
      return {
        components,
        error: `Foro \`${holeId}\` assegnato più di una volta.`,
      };
    }
    const occupiedBy = occupiedByOthers.get(`${breadboardId}:${holeId}`);
    if (occupiedBy) {
      return {
        components,
        error: `Foro \`${holeId}\` già occupato dal componente \`${occupiedBy}\`.`,
      };
    }
    seenPorts.add(portId);
    seenHoles.add(holeId);
    normalizedPlacements.push({ portId, holeId });
  }
  const nextComponents = components.map((item) => {
    if (item.kind !== 'breadboard') {
      return item;
    }
    const holes = breadboardHoles(item).map((hole) => {
      let occupant =
        hole.occupant && hole.occupant.componentId === componentId
          ? null
          : hole.occupant
            ? { ...hole.occupant }
            : null;
      if (item.id === breadboardId) {
        const placement = normalizedPlacements.find((entry) => entry.holeId === hole.id);
        if (placement) {
          occupant = { componentId, portId: placement.portId };
        }
      }
      return { ...hole, occupant };
    });
    return { ...item, holes };
  });
  return { components: nextComponents, error: null };
}

/** Remove all hole references to a component (drag-off, delete, move). */
export function unseatComponent(
  components: CircuitComponent[],
  componentId: string,
): CircuitComponent[] {
  let changed = false;
  const nextComponents = components.map((component) => {
    if (component.kind !== 'breadboard') {
      return component;
    }
    const holes = breadboardHoles(component);
    let boardChanged = false;
    const nextHoles = holes.map((hole) => {
      if (hole.occupant?.componentId === componentId) {
        boardChanged = true;
        return { ...hole, occupant: null };
      }
      return hole;
    });
    if (!boardChanged) {
      return component;
    }
    changed = true;
    return { ...component, holes: nextHoles };
  });
  return changed ? nextComponents : components;
}

interface ComponentBounds {
  left: number;
  top: number;
  right: number;
  bottom: number;
  centerX: number;
  centerY: number;
}

function componentBounds(component: CircuitComponent): ComponentBounds {
  const definition = componentDefinition(
    component.kind,
    component.properties,
    component.hardware,
  );
  const rotation = ((component.rotation || 0) % 360 + 360) % 360;
  const quarterTurn = rotation === 90 || rotation === 270;
  const width = quarterTurn ? definition.height : definition.width;
  const height = quarterTurn ? definition.width : definition.height;
  const centerX = component.x + definition.width / 2;
  const centerY = component.y + definition.height / 2;
  return {
    left: centerX - width / 2,
    top: centerY - height / 2,
    right: centerX + width / 2,
    bottom: centerY + height / 2,
    centerX,
    centerY,
  };
}

function containsPoint(bounds: ComponentBounds, x: number, y: number, margin = 0): boolean {
  return (
    x >= bounds.left - margin &&
    x <= bounds.right + margin &&
    y >= bounds.top - margin &&
    y <= bounds.bottom + margin
  );
}

export const BREADBOARD_MOUNT_TOLERANCE = 10;

/**
 * Drop-time seating: compute candidate pin->hole placements geometrically,
 * snap the component so its first seated pin aligns to its hole, then call
 * seatComponent atomically. Geometry is only used here, never during moves.
 */
export function autoSeatComponent(
  components: CircuitComponent[],
  componentId: string,
): CircuitComponent[] | null {
  const component = components.find((item) => item.id === componentId);
  if (!component || !isMountableComponentKind(component.kind)) {
    return null;
  }
  const targetPorts = componentPorts(component);
  let chosenBoard: CircuitComponent | null = null;
  let chosenPlacements: HolePlacement[] = [];
  let chosenDelta = { x: 0, y: 0 };
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const board of components) {
    if (board.kind !== 'breadboard') {
      continue;
    }
    const boardBounds = componentBounds(board);
    const boardPorts = componentPorts(board);
    const portById = new Map(boardPorts.map((port) => [port.portId, port]));
    const boardHoles = breadboardHoles(board);
    const freeHoles = boardHoles.filter(
      (hole) =>
        !hole.occupant || hole.occupant.componentId === componentId,
    );
    if (freeHoles.length === 0) {
      continue;
    }
    const matchingPorts = targetPorts.filter((port) =>
      containsPoint(boardBounds, port.x, port.y, BREADBOARD_MOUNT_TOLERANCE),
    );
    if (matchingPorts.length === 0) {
      continue;
    }
    const usedHoles = new Set<string>();
    const placements: HolePlacement[] = [];
    let nearest = Number.POSITIVE_INFINITY;
    for (const port of matchingPorts) {
      let bestHoleId: string | null = null;
      let bestHoleDistance = Number.POSITIVE_INFINITY;
      for (const hole of freeHoles) {
        if (usedHoles.has(hole.id)) {
          continue;
        }
        const holePort = portById.get(hole.id);
        if (!holePort) {
          continue;
        }
        const distance = Math.hypot(holePort.x - port.x, holePort.y - port.y);
        if (
          distance <= BREADBOARD_MOUNT_TOLERANCE &&
          distance < bestHoleDistance
        ) {
          bestHoleDistance = distance;
          bestHoleId = hole.id;
        }
      }
      if (!bestHoleId) {
        continue;
      }
      usedHoles.add(bestHoleId);
      placements.push({ portId: port.portId, holeId: bestHoleId });
      nearest = Math.min(nearest, bestHoleDistance);
    }
    if (placements.length === 0 || nearest >= bestDistance) {
      continue;
    }
    const firstPlacement = placements[0];
    const firstPort = targetPorts.find((port) => port.portId === firstPlacement.portId);
    const firstHole = portById.get(firstPlacement.holeId);
    if (!firstPort || !firstHole) {
      continue;
    }
    chosenBoard = board;
    chosenPlacements = placements;
    chosenDelta = {
      x: Math.round(firstHole.x - firstPort.x),
      y: Math.round(firstHole.y - firstPort.y),
    };
    bestDistance = nearest;
  }
  if (!chosenBoard || chosenPlacements.length === 0) {
    return null;
  }
  const movedComponents = components.map((item) =>
    item.id === componentId
      ? { ...item, x: item.x + chosenDelta.x, y: item.y + chosenDelta.y }
      : item,
  );
  const result = seatComponent(
    movedComponents,
    componentId,
    chosenBoard.id,
    chosenPlacements,
  );
  return result.error ? null : result.components;
}

/**
 * Binding move rule: the group is exactly the breadboard plus components whose
 * pins occupy its holes. Wires are electrical links and never expand the group.
 */
export function breadboardMoveGroupIds(
  components: CircuitComponent[],
  breadboardId: string,
): string[] {
  const root = components.find((component) => component.id === breadboardId);
  if (!root || root.kind !== 'breadboard') {
    return [];
  }
  const group = [breadboardId];
  for (const componentId of mountedComponentIds(root)) {
    if (componentId === breadboardId || group.includes(componentId)) {
      continue;
    }
    const target = components.find((component) => component.id === componentId);
    if (!target || target.kind === 'board' || target.kind === 'breadboard') {
      continue;
    }
    group.push(componentId);
  }
  return group;
}

export interface BoardPin {
  key: string;
  label: string;
  alias: string;
  gpio: number | null;
  role: 'power' | 'signal' | 'flash' | 'control';
  side: 'left' | 'right';
  row: number;
}

export const ESP8266_PINS: BoardPin[] = [
  { key: 'A0', label: 'A0', alias: 'ADC0', gpio: 0, role: 'signal', side: 'left', row: 1 },
  { key: 'RSV1', label: 'RSV', alias: 'riservato', gpio: null, role: 'control', side: 'left', row: 2 },
  { key: 'RSV2', label: 'RSV', alias: 'riservato', gpio: null, role: 'control', side: 'left', row: 3 },
  { key: 'SD3', label: 'SD3', alias: 'GPIO10', gpio: 10, role: 'flash', side: 'left', row: 4 },
  { key: 'SD2', label: 'SD2', alias: 'GPIO9', gpio: 9, role: 'flash', side: 'left', row: 5 },
  { key: 'SD1', label: 'SD1', alias: 'GPIO8', gpio: 8, role: 'flash', side: 'left', row: 6 },
  { key: 'CMD', label: 'CMD', alias: 'GPIO11', gpio: 11, role: 'flash', side: 'left', row: 7 },
  { key: 'SD0', label: 'SD0', alias: 'GPIO7', gpio: 7, role: 'flash', side: 'left', row: 8 },
  { key: 'CLK', label: 'CLK', alias: 'GPIO6', gpio: 6, role: 'flash', side: 'left', row: 9 },
  { key: 'GND1', label: 'GND', alias: 'terra', gpio: null, role: 'power', side: 'left', row: 10 },
  { key: '3V3_1', label: '3V3', alias: 'alimentazione', gpio: null, role: 'power', side: 'left', row: 11 },
  { key: 'EN', label: 'EN', alias: 'chip enable', gpio: null, role: 'control', side: 'left', row: 12 },
  { key: 'RST', label: 'RST', alias: 'reset', gpio: null, role: 'control', side: 'left', row: 13 },
  { key: 'GND2', label: 'GND', alias: 'terra', gpio: null, role: 'power', side: 'left', row: 14 },
  { key: 'VIN', label: 'VIN', alias: 'alimentazione 5 V', gpio: null, role: 'power', side: 'left', row: 15 },
  { key: 'D0', label: 'D0', alias: 'GPIO16', gpio: 16, role: 'signal', side: 'right', row: 1 },
  { key: 'D1', label: 'D1', alias: 'GPIO5', gpio: 5, role: 'signal', side: 'right', row: 2 },
  { key: 'D2', label: 'D2', alias: 'GPIO4', gpio: 4, role: 'signal', side: 'right', row: 3 },
  { key: 'D3', label: 'D3', alias: 'GPIO0', gpio: 0, role: 'signal', side: 'right', row: 4 },
  { key: 'D4', label: 'D4', alias: 'GPIO2', gpio: 2, role: 'signal', side: 'right', row: 5 },
  { key: '3V3_2', label: '3V3', alias: 'alimentazione', gpio: null, role: 'power', side: 'right', row: 6 },
  { key: 'GND3', label: 'GND', alias: 'terra', gpio: null, role: 'power', side: 'right', row: 7 },
  { key: 'D5', label: 'D5', alias: 'GPIO14', gpio: 14, role: 'signal', side: 'right', row: 8 },
  { key: 'D6', label: 'D6', alias: 'GPIO12', gpio: 12, role: 'signal', side: 'right', row: 9 },
  { key: 'D7', label: 'D7', alias: 'GPIO13', gpio: 13, role: 'signal', side: 'right', row: 10 },
  { key: 'D8', label: 'D8', alias: 'GPIO15', gpio: 15, role: 'signal', side: 'right', row: 11 },
  { key: 'RX', label: 'RX', alias: 'GPIO3', gpio: 3, role: 'signal', side: 'right', row: 12 },
  { key: 'TX', label: 'TX', alias: 'GPIO1', gpio: 1, role: 'signal', side: 'right', row: 13 },
  { key: 'GND4', label: 'GND', alias: 'terra', gpio: null, role: 'power', side: 'right', row: 14 },
  { key: '3V3_3', label: '3V3', alias: 'alimentazione', gpio: null, role: 'power', side: 'right', row: 15 },
];

export const ESP8266_WIDTH = 236;
export const ESP8266_HEIGHT = 352;

export function esp8266BoardDefinition(): ComponentDefinition {
  const ports: Record<string, PortDefinition> = {};
  for (const pin of ESP8266_PINS) {
    ports[pin.key] = {
      x: pin.side === 'left' ? 14 : ESP8266_WIDTH - 14,
      y: 32 + (pin.row - 1) * 21,
      label: pin.label,
      title: `${pin.label} · ${pin.alias}`,
    };
  }
  return { width: ESP8266_WIDTH, height: ESP8266_HEIGHT, ports };
}

export function boardPinAliasTitle(hardware: string | undefined, portId: string): string {
  if ((hardware || '').toUpperCase() !== 'ESP8266') {
    return portId;
  }
  const pin = ESP8266_PINS.find((item) => item.key === portId);
  return pin ? `${pin.key} ${pin.alias}` : portId;
}

const DEFINITIONS: Record<ComponentKind, ComponentDefinition> = {
  breadboard: breadboardBaseGeometry(10, 30),
  board: {
    width: 220,
    height: 150,
    ports: {
      '3V3': { x: 0, y: 35, label: '3V3' },
      GND: { x: 0, y: 65, label: 'GND' },
      D1: { x: 0, y: 95, label: 'D1' },
      D2: { x: 0, y: 125, label: 'D2' },
      A0: { x: 220, y: 35, label: 'A0' },
      D0: { x: 0, y: 20, label: 'D0' },
      D3: { x: 0, y: 110, label: 'D3' },
      D4: { x: 0, y: 125, label: 'D4' },
      D5: { x: 0, y: 140, label: 'D5' },
      D6: { x: 0, y: 155, label: 'D6' },
      D7: { x: 0, y: 170, label: 'D7' },
      D8: { x: 0, y: 185, label: 'D8' },
    },
  },
  led: {
    width: 70,
    height: 90,
    ports: {
      a: { x: 20, y: 86, label: 'A' },
      k: { x: 50, y: 86, label: 'K' },
    },
  },
  resistor: {
    width: 105,
    height: 40,
    ports: {
      p1: { x: 0, y: 20, label: '1' },
      p2: { x: 105, y: 20, label: '2' },
    },
  },
  pushbutton: {
    width: 80,
    height: 70,
    ports: {
      p1: { x: 20, y: 66, label: '1' },
      p2: { x: 65, y: 66, label: '2' },
    },
  },
  power: {
    width: 90,
    height: 80,
    ports: {
      minus: { x: 25, y: 74, label: '-' },
      plus: { x: 70, y: 74, label: '+' },
    },
  },
};

let idCounter = 0;

export function nextComponentId(kind: ComponentKind): string {
  idCounter += 1;
  return `${kind}-${Date.now().toString(36)}-${idCounter}`;
}

export function nextWireId(): string {
  idCounter += 1;
  return `wire-${Date.now().toString(36)}-${idCounter}`;
}

export function nextWireColor(index: number): string {
  return WIRE_COLORS[index % WIRE_COLORS.length];
}

export function nextBendId(): string {
  idCounter += 1;
  return `bend-${Date.now().toString(36)}-${idCounter}`;
}

export function componentDefinition(
  kind: ComponentKind,
  properties?: WidgetProperties,
  hardware?: string,
): ComponentDefinition {
  if (kind === 'breadboard') {
    return breadboardGeometry(properties || defaultWidgetProperties('breadboard'));
  }
  if (kind === 'board' && (hardware || '').toUpperCase() === 'ESP8266') {
    return esp8266BoardDefinition();
  }
  if (kind === 'board') {
    const pins: Record<string, PortDefinition> = { ...DEFINITIONS.board.ports };
    if ((hardware || '').toUpperCase() === 'ESP32_C3') {
      let offset = 0;
      for (const key of ['D0', 'D3', 'D4', 'D5', 'D6', 'D7', 'D8', 'D9', 'D10', 'RX', 'TX', 'EN', 'BOOT']) {
        pins[key] = { x: offset % 2 === 0 ? 0 : 220, y: 20 + Math.floor(offset / 2) * 20, label: key };
        offset += 1;
      }
    }
    if ((hardware || '').toUpperCase() === 'RPI_PICO') {
      let offset = 0;
      for (const key of ['GP0', 'GP1', 'GP2', 'GP3', 'GP4', 'GP5', 'GP6', 'GP7', 'GP8', 'GP9', 'GP10', 'GP11', 'GP12', 'GP13', 'GP14', 'GP15', 'GP16', 'GP17', 'GP18', 'GP19', 'GP20', 'GP21', 'GP22', 'GP26', 'GP27', 'GP28', 'VBUS', 'VSYS', '3V3_EN', 'RUN']) {
        pins[key] = { x: offset % 2 === 0 ? 0 : 220, y: 15 + Math.floor(offset / 2) * 16, label: key };
        offset += 1;
      }
    }
    return { ...DEFINITIONS.board, ports: pins };
  }
  return DEFINITIONS[kind];
}

export function paletteItems(hardwareCodes: string[] = []): PaletteItem[] {
  const boards = hardwareCodes.length > 0 ? hardwareCodes : DEFAULT_BOARD_HARDWARE;
  const uniqueBoards = [...new Set(boards)];
  return [
    {
      key: 'breadboard',
      kind: 'breadboard',
      label: 'Breadboard',
      description: 'Breadboard con due strisce collegate',
      propertyHint: 'Colore corpo',
    },
    ...uniqueBoards.map((code) => ({
      key: `board:${code}`,
      kind: 'board' as const,
      label: `Board ${hardwareLabel(code)}`,
      description: `Board hardware ${code}`,
      propertyHint: 'Colore scheda, nome',
      hardware: code,
    })),
    {
      key: 'led',
      kind: 'led',
      label: 'LED',
      description: 'Diodo LED con anodo e catodo',
      propertyHint: 'Colore, nome',
    },
    {
      key: 'resistor',
      kind: 'resistor',
      label: 'Resistenza',
      description: 'Resistenza assiale reale con bande colore',
      propertyHint: 'Valore Ω, bande colore',
    },
    {
      key: 'pushbutton',
      kind: 'pushbutton',
      label: 'Pulsante',
      description: 'Pulsante con contatto NA o NC',
      propertyHint: 'Colore, contatto',
    },
    {
      key: 'power',
      kind: 'power',
      label: 'Alimentazione',
      description: 'Generatore DC con tensione configurabile',
      propertyHint: 'Tensione, nome',
    },
  ];
}

export function widgetLabelForHardware(hardware: string): string {
  return hardwareLabel(hardware);
}

export function autoDerivedLabel(kind: ComponentKind, label: string | undefined): boolean {
  const text = (label || '').trim();
  if (!text) {
    return true;
  }
  if (kind === 'resistor') {
    return /^\d+(?:[.,]\d+)?\s*(?:k)?Ω$/i.test(text) || text === 'Resistenza';
  }
  if (kind === 'power') {
    return /^\d+(?:[.,]\d+)?\s*V$/i.test(text) || text === 'Alimentazione';
  }
  if (kind === 'board') {
    return (
      text === 'Board' ||
      DEFAULT_BOARD_HARDWARE.includes(text) ||
      DEFAULT_BOARD_HARDWARE.some((code) => hardwareLabel(code) === text)
    );
  }
  if (kind === 'led') {
    return text === 'LED';
  }
  if (kind === 'pushbutton') {
    return text === 'Pulsante';
  }
  if (kind === 'breadboard') {
    return text === 'Breadboard';
  }
  return false;
}

export function defaultLabelForComponent(
  kind: ComponentKind,
  properties: WidgetProperties,
  hardware?: string,
): string {
  switch (kind) {
    case 'board':
      return hardware ? widgetLabelForHardware(hardware) : 'Board';
    case 'resistor':
      return formatResistance(properties.resistanceOhm || 220);
    case 'power':
      return formatVoltage(properties.voltage || 3.3);
    case 'led':
      return 'LED';
    case 'pushbutton':
      return 'Pulsante';
    case 'breadboard':
      return 'Breadboard';
  }
}

export function createComponentFromPalette(
  item: PaletteItem,
  x: number,
  y: number,
): CircuitComponent {
  const properties = defaultWidgetProperties(item.kind);
  return {
    id: nextComponentId(item.kind),
    kind: item.kind,
    x: Math.round(x / 10) * 10,
    y: Math.round(y / 10) * 10,
    rotation: 0,
    label: defaultLabelForComponent(item.kind, properties, item.hardware),
    hardware: item.hardware,
    pressed: item.kind === 'pushbutton' ? false : undefined,
    properties,
    ...(item.kind === 'breadboard'
      ? { holes: materializeBreadboardHoles(properties) }
      : {}),
  };
}

export function rotateLocalPoint(
  x: number,
  y: number,
  width: number,
  height: number,
  rotation: number,
): { x: number; y: number } {
  const radians = (rotation * Math.PI) / 180;
  const dx = x - width / 2;
  const dy = y - height / 2;
  const cos = Math.cos(radians);
  const sin = Math.sin(radians);
  return {
    x: width / 2 + dx * cos - dy * sin,
    y: height / 2 + dx * sin + dy * cos,
  };
}

export function resolvePortId(component: CircuitComponent, portId: string): string {
  if (component.kind === 'breadboard') {
    return portId.toUpperCase();
  }
  if (component.kind === 'board' && (component.hardware || '').toUpperCase() === 'ESP8266') {
    if (portId === '3V3') return '3V3_1';
    if (portId === 'GND') return 'GND1';
  }
  return portId;
}

export function canonicalEndpoint(
  components: CircuitComponent[],
  endpoint: WireEndpoint,
): WireEndpoint {
  const component = components.find((item) => item.id === endpoint.componentId);
  if (!component) {
    return endpoint;
  }
  return { ...endpoint, portId: resolvePortId(component, endpoint.portId) };
}

export function componentPorts(component: CircuitComponent): PositionedPort[] {
  const definition = componentDefinition(component.kind, component.properties, component.hardware);
  return Object.entries(definition.ports).map(([portId, port]) => {
    const rotated = rotateLocalPoint(
      port.x,
      port.y,
      definition.width,
      definition.height,
      component.rotation,
    );
    return {
      ...port,
      componentId: component.id,
      portId,
      x: component.x + rotated.x,
      y: component.y + rotated.y,
    };
  });
}

export function portPosition(
  components: CircuitComponent[],
  endpoint: WireEndpoint,
): PositionedPort | null {
  const component = components.find((item) => item.id === endpoint.componentId);
  if (!component) {
    return null;
  }
  const resolved = resolvePortId(component, endpoint.portId);
  return (
    componentPorts(component).find((port) => port.portId === resolved) || null
  );
}

export function findPortNear(
  components: CircuitComponent[],
  x: number,
  y: number,
  radius = 16,
): PositionedPort | null {
  let best: PositionedPort | null = null;
  let bestDistance = radius;
  for (const component of components) {
    for (const port of componentPorts(component)) {
      const distance = Math.hypot(port.x - x, port.y - y);
      if (distance <= bestDistance) {
        best = port;
        bestDistance = distance;
      }
    }
  }
  return best;
}

class DisjointSet {
  private parent = new Map<string, string>();

  find(key: string): string {
    if (!this.parent.has(key)) {
      this.parent.set(key, key);
      return key;
    }
    let root = key;
    while (this.parent.get(root) !== root) {
      root = this.parent.get(root) as string;
    }
    let current = key;
    while (this.parent.get(current) !== root) {
      const next = this.parent.get(current) as string;
      this.parent.set(current, root);
      current = next;
    }
    return root;
  }

  union(a: string, b: string): void {
    const rootA = this.find(a);
    const rootB = this.find(b);
    if (rootA !== rootB) {
      this.parent.set(rootB, rootA);
    }
  }

  connected(a: string, b: string): boolean {
    return this.find(a) === this.find(b);
  }
}

function portKey(endpoint: WireEndpoint): string {
  return `${endpoint.componentId}:${endpoint.portId}`;
}

function buildGraph(circuit: CircuitState, includeResistors: boolean): DisjointSet {
  const graph = new DisjointSet();
  const connect = (a: WireEndpoint, b: WireEndpoint) =>
    graph.union(portKey(canonicalEndpoint(circuit.components, a)), portKey(canonicalEndpoint(circuit.components, b)));
  for (const wire of circuit.wires) {
    connect(wire.from, wire.to);
  }
  for (const component of circuit.components) {
    if (component.kind === 'breadboard') {
      const props = componentProperties(component);
      const rows = clampBreadboardRows(props.rows ?? 10);
      const columns = clampBreadboardColumns(props.columns ?? 30);
      const topRows = Math.ceil(rows / 2);
      const connectStrip = (pins: string[]) => {
        for (let index = 1; index < pins.length; index += 1) {
          connect(
            { componentId: component.id, portId: pins[0] },
            { componentId: component.id, portId: pins[index] },
          );
        }
      };
      for (let column = 1; column <= columns; column += 1) {
        connectStrip(
          BREADBOARD_ROW_LETTERS.slice(0, topRows)
            .split('')
            .map((letter) => `${letter}${column}`),
        );
        connectStrip(
          BREADBOARD_ROW_LETTERS.slice(topRows, rows)
            .split('')
            .map((letter) => `${letter}${column}`),
        );
      }
      for (const prefix of ['T+', 'T-', 'B+', 'B-']) {
        connectStrip(
          Array.from({ length: BREADBOARD_RAIL_HOLES }, (_, index) => `${prefix}${index + 1}`),
        );
      }
      for (const hole of breadboardHoles(component)) {
        if (!hole.occupant) {
          continue;
        }
        connect(
          { componentId: hole.occupant.componentId, portId: hole.occupant.portId },
          { componentId: component.id, portId: hole.id },
        );
      }
    } else if (component.kind === 'board') {
      // Physically repeated supply/ground pins on a board belong to the same
      // electrical nets (e.g. ESP8266 3V3_1..3V3_3 and GND1..GND4).
      for (const prefix of ['3V3', 'GND']) {
        const matching = componentPorts(component)
          .map((port) => port.portId)
          .filter((portId) => portId.startsWith(prefix));
        for (let index = 1; index < matching.length; index += 1) {
          connect(
            { componentId: component.id, portId: matching[0] },
            { componentId: component.id, portId: matching[index] },
          );
        }
      }
    } else if (component.kind === 'resistor') {
      const ohms = normalizeResistance(component);
      const conducts = includeResistors ? ohms > 0 : ohms <= 0;
      if (conducts) {
        connect(
          { componentId: component.id, portId: 'p1' },
          { componentId: component.id, portId: 'p2' },
        );
      }
    } else if (component.kind === 'pushbutton') {
      const contactType = componentProperties(component).contactType || 'NO';
      const closed =
        contactType === 'NC' ? !component.pressed : Boolean(component.pressed);
      if (closed) {
        connect(
          { componentId: component.id, portId: 'p1' },
          { componentId: component.id, portId: 'p2' },
        );
      }
    }
  }
  return graph;
}

export function simulateCircuit(circuit: CircuitState): SimulationState {
  const fullGraph = buildGraph(circuit, true);
  const noResistorGraph = buildGraph(circuit, false);
  const sources: Array<{
    positive: WireEndpoint;
    negative: WireEndpoint;
  }> = [];
  for (const component of circuit.components) {
    if (component.kind === 'power') {
      sources.push({
        positive: { componentId: component.id, portId: 'plus' },
        negative: { componentId: component.id, portId: 'minus' },
      });
    } else if (component.kind === 'board') {
      sources.push({
        positive: { componentId: component.id, portId: resolvePortId(component, '3V3') },
        negative: { componentId: component.id, portId: resolvePortId(component, 'GND') },
      });
    }
  }
  const warnings: string[] = [];
  let shortCircuit = false;
  for (const source of sources) {
    if (noResistorGraph.connected(portKey(source.positive), portKey(source.negative))) {
      shortCircuit = true;
    }
  }
  if (shortCircuit) {
    warnings.push('Cortocircuito: alimentazione collegata direttamente a GND.');
  }
  for (const component of circuit.components) {
    if (component.kind === 'resistor' && normalizeResistance(component) <= 0) {
      warnings.push('Resistenza non valida: imposta un valore maggiore di 0 Ω.');
      break;
    }
  }
  const litLeds: Record<string, boolean> = {};
  let powered = false;
  for (const component of circuit.components) {
    if (component.kind !== 'led') {
      continue;
    }
    const anode = { componentId: component.id, portId: 'a' };
    const cathode = { componentId: component.id, portId: 'k' };
    let lit = false;
    let unprotected = false;
    for (const source of sources) {
      const anodePowered = fullGraph.connected(portKey(anode), portKey(source.positive));
      const cathodeGrounded = fullGraph.connected(portKey(cathode), portKey(source.negative));
      if (anodePowered && cathodeGrounded && !shortCircuit) {
        lit = true;
        if (
          noResistorGraph.connected(portKey(anode), portKey(source.positive)) &&
          noResistorGraph.connected(portKey(cathode), portKey(source.negative))
        ) {
          unprotected = true;
        }
      }
    }
    litLeds[component.id] = lit;
    if (lit) {
      powered = true;
    }
    if (unprotected && !warnings.some((item) => item.includes('senza resistenza'))) {
      warnings.push('LED senza resistenza: aggiungi una resistenza in serie.');
    }
  }
  return { powered, shortCircuit, litLeds, warnings };
}

export function rotateComponent(component: CircuitComponent): CircuitComponent {
  return { ...component, rotation: (component.rotation + 90) % 360 };
}

const STARTER_BREADBOARD_POSITION = { x: 336, y: 300 };
const STARTER_BREADBOARD_PROPERTIES: WidgetProperties = {
  breadboardColor: 'white',
  rows: 10,
  columns: 30,
  orientation: 'horizontal',
  showLabels: true,
};
const STARTER_COMPONENT_PROPERTIES: Record<string, WidgetProperties> = {
  'resistor-1': { resistanceOhm: 220 },
  'button-1': { color: 'red', contactType: 'NO' },
  'led-1': { color: 'red' },
};
const STARTER_COMPONENT_KINDS: Record<string, ComponentKind> = {
  'resistor-1': 'resistor',
  'button-1': 'pushbutton',
  'led-1': 'led',
};
const STARTER_SEATS: Array<{
  componentId: string;
  placements: HolePlacement[];
}> = [
  {
    componentId: 'resistor-1',
    placements: [
      { portId: 'p1', holeId: 'C4' },
      { portId: 'p2', holeId: 'C11' },
    ],
  },
  {
    componentId: 'button-1',
    placements: [
      { portId: 'p1', holeId: 'C14' },
      { portId: 'p2', holeId: 'C17' },
    ],
  },
  {
    componentId: 'led-1',
    placements: [
      { portId: 'a', holeId: 'C20' },
      { portId: 'k', holeId: 'C22' },
    ],
  },
];

function starterSeatedPosition(
  componentId: string,
  anchorPortId: string,
  anchorHoleId: string,
): { x: number; y: number } {
  const kind = STARTER_COMPONENT_KINDS[componentId];
  const properties = STARTER_COMPONENT_PROPERTIES[componentId];
  const definition = componentDefinition(kind, properties);
  const localPort = definition.ports[anchorPortId];
  const hole = breadboardBaseGeometry(10, 30).ports[anchorHoleId];
  return {
    x: Math.round(STARTER_BREADBOARD_POSITION.x + hole.x - localPort.x),
    y: Math.round(STARTER_BREADBOARD_POSITION.y + hole.y - localPort.y),
  };
}

const STARTER_POSITIONS: Record<string, { x: number; y: number }> = {
  // Seated series layout: board on the left, resistor, pushbutton and LED
  // inserted into breadboard row C holes so their pins are physically mounted.
  'board-1': { x: 32, y: 112 },
  'breadboard-1': { ...STARTER_BREADBOARD_POSITION },
  'resistor-1': starterSeatedPosition('resistor-1', 'p1', 'C4'),
  'button-1': starterSeatedPosition('button-1', 'p1', 'C14'),
  'led-1': starterSeatedPosition('led-1', 'a', 'C20'),
};

const COMPACT_STARTER_POSITIONS: Record<string, { x: number; y: number }> = {
  'board-1': { x: 32, y: 112 },
  'breadboard-1': { x: 336, y: 300 },
  'resistor-1': { x: 344, y: 124 },
  'button-1': { x: 496, y: 100 },
  'led-1': { x: 632, y: 92 },
};

const LEGACY_STARTER_POSITIONS: Record<string, { x: number; y: number }> = {
  'board-1': { x: 30, y: 70 },
  'breadboard-1': { x: 300, y: 70 },
  'resistor-1': { x: 850, y: 180 },
  'led-1': { x: 1040, y: 160 },
  'button-1': { x: 520, y: 430 },
};

export function defaultStarterCircuit(): CircuitState {
  let components: CircuitComponent[] = [
    {
      id: 'board-1',
      kind: 'board',
      x: STARTER_POSITIONS['board-1'].x,
      y: STARTER_POSITIONS['board-1'].y,
      rotation: 0,
      label: 'ESP8266',
      hardware: 'ESP8266',
      properties: {},
    },
    {
      id: 'breadboard-1',
      kind: 'breadboard',
      x: STARTER_POSITIONS['breadboard-1'].x,
      y: STARTER_POSITIONS['breadboard-1'].y,
      rotation: 0,
      label: 'Breadboard',
      properties: { ...STARTER_BREADBOARD_PROPERTIES },
      holes: materializeBreadboardHoles(STARTER_BREADBOARD_PROPERTIES),
    },
    {
      id: 'resistor-1',
      kind: 'resistor',
      x: STARTER_POSITIONS['resistor-1'].x,
      y: STARTER_POSITIONS['resistor-1'].y,
      rotation: 0,
      label: '220 Ω',
      properties: { ...STARTER_COMPONENT_PROPERTIES['resistor-1'] },
    },
    {
      id: 'led-1',
      kind: 'led',
      x: STARTER_POSITIONS['led-1'].x,
      y: STARTER_POSITIONS['led-1'].y,
      rotation: 0,
      label: 'LED',
      properties: { ...STARTER_COMPONENT_PROPERTIES['led-1'] },
    },
    {
      id: 'button-1',
      kind: 'pushbutton',
      x: STARTER_POSITIONS['button-1'].x,
      y: STARTER_POSITIONS['button-1'].y,
      rotation: 0,
      label: 'Pulsante',
      pressed: false,
      properties: { ...STARTER_COMPONENT_PROPERTIES['button-1'] },
    },
  ];
  for (const seat of STARTER_SEATS) {
    const result = seatComponent(
      components,
      seat.componentId,
      'breadboard-1',
      seat.placements,
    );
    if (!result.error) {
      components = result.components;
    }
  }
  return {
    components,
    wires: [
      {
        id: 'wire-1',
        from: { componentId: 'board-1', portId: '3V3_2' },
        to: { componentId: 'resistor-1', portId: 'p1' },
        color: '#dc2626',
      },
      {
        id: 'wire-2',
        from: { componentId: 'resistor-1', portId: 'p2' },
        to: { componentId: 'button-1', portId: 'p1' },
        color: '#f59e0b',
      },
      {
        id: 'wire-3',
        from: { componentId: 'button-1', portId: 'p2' },
        to: { componentId: 'led-1', portId: 'a' },
        color: '#0b5cad',
      },
      {
        id: 'wire-4',
        from: { componentId: 'led-1', portId: 'k' },
        to: { componentId: 'breadboard-1', portId: 'T-15' },
        color: '#16a34a',
      },
      {
        id: 'wire-5',
        from: { componentId: 'breadboard-1', portId: 'T-1' },
        to: { componentId: 'board-1', portId: 'GND3' },
        color: '#16a34a',
      },
    ],
  };
}

function canonicalWirePair(
  circuit: CircuitState,
  wire: CircuitWire,
): [string, string] {
  const from = canonicalEndpoint(circuit.components, wire.from);
  const to = canonicalEndpoint(circuit.components, wire.to);
  const left = `${from.componentId}:${from.portId}`;
  const right = `${to.componentId}:${to.portId}`;
  return left <= right ? [left, right] : [right, left];
}

function wireLinks(
  circuit: CircuitState,
  aId: string,
  aPort: string,
  bId: string,
  bPort: string,
): boolean {
  const a = canonicalEndpoint(circuit.components, { componentId: aId, portId: aPort });
  const b = canonicalEndpoint(circuit.components, { componentId: bId, portId: bPort });
  const pair = [`${a.componentId}:${a.portId}`, `${b.componentId}:${b.portId}`].sort();
  return circuit.wires.some((wire) => {
    const current = canonicalWirePair(circuit, wire);
    return current[0] === pair[0] && current[1] === pair[1];
  });
}

function matchesStarterPositions(
  circuit: CircuitState,
  positions: Record<string, { x: number; y: number }>,
): boolean {
  return Object.entries(positions).every(([id, expected]) => {
    const component = circuit.components.find((item) => item.id === id);
    return Boolean(
      component &&
        component.x === expected.x &&
        component.y === expected.y &&
        component.rotation === 0,
    );
  });
}

function starterWireKeys(
  circuit: CircuitState,
  includesLegacyPattern: boolean,
  seriesPattern: boolean,
): Set<string> {
  const keys = new Set<string>();
  const add = (aId: string, aPort: string, bId: string, bPort: string) => {
    const a = canonicalEndpoint(circuit.components, { componentId: aId, portId: aPort });
    const b = canonicalEndpoint(circuit.components, { componentId: bId, portId: bPort });
    keys.add([`${a.componentId}:${a.portId}`, `${b.componentId}:${b.portId}`].sort().join('|'));
  };
  add('board-1', '3V3', 'resistor-1', 'p1');
  add('board-1', '3V3_2', 'resistor-1', 'p1');
  add('resistor-1', 'p2', 'led-1', 'a');
  add('led-1', 'k', 'board-1', 'GND');
  add('button-1', 'p1', 'board-1', 'D1');
  add('button-1', 'p2', 'board-1', 'GND');
  add('resistor-1', 'p2', 'button-1', 'p1');
  add('button-1', 'p2', 'led-1', 'a');
  add('led-1', 'k', 'breadboard-1', 'T-15');
  add('breadboard-1', 'T-1', 'board-1', 'GND3');
  if (includesLegacyPattern) {
    add('resistor-1', 'p2', 'led-1', 'a');
  }
  if (seriesPattern) {
    add('resistor-1', 'p2', 'button-1', 'p1');
  }
  return keys;
}

/**
 * Migrates the old always-on starter circuit, the previous sprawling series
 * layout and the previous compact floating layout to the mounted series
 * example (components seated in breadboard holes), preserving custom
 * components, properties, extra wires and project files.
 */
export function migrateLegacyStarterCircuit(circuit: CircuitState): CircuitState {
  const board = circuit.components.find((component) => component.id === 'board-1');
  const breadboard = circuit.components.find(
    (component) => component.id === 'breadboard-1',
  );
  const resistor = circuit.components.find((component) => component.id === 'resistor-1');
  const led = circuit.components.find((component) => component.id === 'led-1');
  const button = circuit.components.find((component) => component.id === 'button-1');
  if (!board || !breadboard || !resistor || !led || !button) {
    return circuit;
  }
  if (matchesStarterPositions(circuit, STARTER_POSITIONS)) {
    return circuit;
  }
  const legacyLayout = matchesStarterPositions(circuit, LEGACY_STARTER_POSITIONS);
  const compactLayout = matchesStarterPositions(circuit, COMPACT_STARTER_POSITIONS);
  if (!legacyLayout && !compactLayout) {
    return circuit;
  }
  const legacyPattern =
    wireLinks(circuit, resistor.id, 'p2', led.id, 'a') &&
    wireLinks(circuit, button.id, 'p1', board.id, 'D1') &&
    wireLinks(circuit, button.id, 'p2', board.id, 'GND1');
  const previousSeriesPattern =
    wireLinks(circuit, board.id, '3V3', resistor.id, 'p1') &&
    wireLinks(circuit, resistor.id, 'p2', button.id, 'p1') &&
    wireLinks(circuit, button.id, 'p2', led.id, 'a') &&
    wireLinks(circuit, led.id, 'k', board.id, 'GND1');
  const compactPattern =
    wireLinks(circuit, board.id, '3V3_2', resistor.id, 'p1') &&
    wireLinks(circuit, resistor.id, 'p2', button.id, 'p1') &&
    wireLinks(circuit, button.id, 'p2', led.id, 'a') &&
    wireLinks(circuit, led.id, 'k', breadboard.id, 'T-15') &&
    wireLinks(circuit, breadboard.id, 'T-1', board.id, 'GND3');
  if (!legacyPattern && !previousSeriesPattern && !compactPattern) {
    return circuit;
  }
  const starterKeys = starterWireKeys(circuit, legacyPattern, previousSeriesPattern);
  const preserved = circuit.wires.filter((wire) => {
    const [left, right] = canonicalWirePair(circuit, wire);
    return !starterKeys.has(`${left}|${right}`);
  });
  let nextId = 1;
  const nextWireId = () => {
    while (preserved.some((wire) => wire.id === `wire-${nextId}`)) {
      nextId += 1;
    }
    const id = `wire-${nextId}`;
    nextId += 1;
    return id;
  };
  const wires: CircuitWire[] = [
    {
      id: nextWireId(),
      from: { componentId: 'board-1', portId: '3V3_2' },
      to: { componentId: 'resistor-1', portId: 'p1' },
      color: '#dc2626',
    },
    {
      id: nextWireId(),
      from: { componentId: 'resistor-1', portId: 'p2' },
      to: { componentId: 'button-1', portId: 'p1' },
      color: '#f59e0b',
    },
    {
      id: nextWireId(),
      from: { componentId: 'button-1', portId: 'p2' },
      to: { componentId: 'led-1', portId: 'a' },
      color: '#0b5cad',
    },
    {
      id: nextWireId(),
      from: { componentId: 'led-1', portId: 'k' },
      to: { componentId: 'breadboard-1', portId: 'T-15' },
      color: '#16a34a',
    },
    {
      id: nextWireId(),
      from: { componentId: 'breadboard-1', portId: 'T-1' },
      to: { componentId: 'board-1', portId: 'GND3' },
      color: '#16a34a',
    },
  ];
  let nextComponents: CircuitComponent[] = circuit.components.map((component) => {
    const position = STARTER_POSITIONS[component.id];
    if (!position) {
      return component;
    }
    if (component.id === 'button-1') {
      return {
        ...component,
        ...position,
        rotation: 0,
        pressed: false,
        properties: {
          ...componentProperties(component),
          contactType: 'NO',
        },
      };
    }
    return { ...component, ...position, rotation: 0 };
  });
  for (const seat of STARTER_SEATS) {
    const result = seatComponent(
      nextComponents,
      seat.componentId,
      'breadboard-1',
      seat.placements,
    );
    if (result.error) {
      return circuit;
    }
    nextComponents = result.components;
  }
  return {
    components: nextComponents,
    wires: [...preserved, ...wires],
  };
}

export function createDefaultProject(template?: SimulatorTemplate): SimulatorProject {
  return {
    name: 'Progetto simulatore',
    hardware: template?.hardware || 'ESP8266',
    firmwareVersion: template?.firmware_version || '1.0.0',
    language: template?.language || 'c',
    code: template?.code || '',
    virtualDeviceId: null,
    ...defaultStarterCircuit(),
  };
}

export function syncBoardComponent(
  circuit: CircuitState,
  hardware: string,
): CircuitState {
  return {
    ...circuit,
    components: circuit.components.map((component) =>
      component.kind === 'board'
        ? { ...component, hardware, label: hardwareLabel(hardware) }
        : component,
    ),
  };
}

export interface Point {
  x: number;
  y: number;
}

function defaultWireControls(start: Point, end: Point): { cp1: Point; cp2: Point } {
  const distance = Math.hypot(end.x - start.x, end.y - start.y);
  const sag = Math.min(50, Math.max(8, distance * 0.16));
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  if (Math.abs(dy) > Math.abs(dx) * 1.4) {
    const side = dx >= 0 ? sag : -sag;
    return {
      cp1: { x: start.x + side, y: start.y + dy * 0.25 },
      cp2: { x: end.x + side, y: end.y - dy * 0.25 },
    };
  }
  return {
    cp1: { x: start.x + dx * 0.28, y: start.y + sag },
    cp2: { x: end.x - dx * 0.28, y: end.y + sag },
  };
}

function cubicPoint(p0: Point, cp1: Point, cp2: Point, p3: Point, t: number): Point {
  const u = 1 - t;
  return {
    x:
      u * u * u * p0.x +
      3 * u * u * t * cp1.x +
      3 * u * t * t * cp2.x +
      t * t * t * p3.x,
    y:
      u * u * u * p0.y +
      3 * u * u * t * cp1.y +
      3 * u * t * t * cp2.y +
      t * t * t * p3.y,
  };
}

export function wireAnchors(
  start: Point,
  end: Point,
  bends: WireBend[] | undefined,
): Point[] {
  return [start, ...(bends || []), end];
}

export function wirePath(
  start: { x: number; y: number },
  end: { x: number; y: number },
  bends: WireBend[] = [],
): string {
  if (bends.length === 0) {
    const { cp1, cp2 } = defaultWireControls(start, end);
    return `M ${start.x} ${start.y} C ${cp1.x} ${cp1.y}, ${cp2.x} ${cp2.y}, ${end.x} ${end.y}`;
  }
  const points = wireAnchors(start, end, bends);
  let path = `M ${points[0].x} ${points[0].y}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const p0 = index === 0 ? points[0] : points[index - 1];
    const p1 = points[index];
    const p2 = points[index + 1];
    const p3 = index + 2 < points.length ? points[index + 2] : points[points.length - 1];
    const cp1 = {
      x: p1.x + (p2.x - p0.x) / 6,
      y: p1.y + (p2.y - p0.y) / 6,
    };
    const cp2 = {
      x: p2.x - (p3.x - p1.x) / 6,
      y: p2.y - (p3.y - p1.y) / 6,
    };
    path += ` C ${cp1.x} ${cp1.y}, ${cp2.x} ${cp2.y}, ${p2.x} ${p2.y}`;
  }
  return path;
}

export function wireMidpoint(
  start: { x: number; y: number },
  end: { x: number; y: number },
  bends: WireBend[] = [],
): Point {
  if (bends.length === 0) {
    const { cp1, cp2 } = defaultWireControls(start, end);
    return cubicPoint(start, cp1, cp2, end, 0.5);
  }
  const points = wireAnchors(start, end, bends);
  let totalLength = 0;
  const segments: Array<{ from: Point; to: Point; length: number }> = [];
  for (let index = 0; index < points.length - 1; index += 1) {
    const length = Math.hypot(
      points[index + 1].x - points[index].x,
      points[index + 1].y - points[index].y,
    );
    segments.push({ from: points[index], to: points[index + 1], length });
    totalLength += length;
  }
  let remaining = totalLength / 2;
  for (const segment of segments) {
    if (remaining <= segment.length || segment === segments[segments.length - 1]) {
      const ratio = segment.length > 0 ? Math.min(1, Math.max(0, remaining / segment.length)) : 0;
      return {
        x: segment.from.x + (segment.to.x - segment.from.x) * ratio,
        y: segment.from.y + (segment.to.y - segment.from.y) * ratio,
      };
    }
    remaining -= segment.length;
  }
  return start;
}

function distanceToSegment(point: Point, a: Point, b: Point): number {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const lengthSquared = dx * dx + dy * dy;
  if (lengthSquared === 0) {
    return Math.hypot(point.x - a.x, point.y - a.y);
  }
  const t = Math.min(
    1,
    Math.max(0, ((point.x - a.x) * dx + (point.y - a.y) * dy) / lengthSquared),
  );
  return Math.hypot(point.x - (a.x + t * dx), point.y - (a.y + t * dy));
}

export const MAX_WIRE_BENDS = 4;

export function snapWirePoint(value: number): number {
  return Math.round(value / 8) * 8;
}

export function wireCanAddBend(wire: CircuitWire): boolean {
  return (wire.bends || []).length < MAX_WIRE_BENDS;
}

export function wireSegmentMidpoints(
  start: Point,
  end: Point,
  bends: WireBend[] = [],
): Array<{ segment: number; point: Point }> {
  const points = wireAnchors(start, end, bends);
  const midpoints: Array<{ segment: number; point: Point }> = [];
  for (let index = 0; index < points.length - 1; index += 1) {
    midpoints.push({
      segment: index,
      point: {
        x: (points[index].x + points[index + 1].x) / 2,
        y: (points[index].y + points[index + 1].y) / 2,
      },
    });
  }
  return midpoints;
}

export function replaceWireEndpoint(
  wire: CircuitWire,
  side: 'from' | 'to',
  endpoint: WireEndpoint,
): CircuitWire {
  return { ...wire, [side]: { ...endpoint } };
}

export function insertWireBend(
  wire: CircuitWire,
  start: Point,
  end: Point,
  x: number,
  y: number,
): { wire: CircuitWire; bend: WireBend } {
  const bends = wire.bends || [];
  const snappedX = snapWirePoint(x);
  const snappedY = snapWirePoint(y);
  if (bends.length >= MAX_WIRE_BENDS) {
    return { wire, bend: bends[bends.length - 1] };
  }
  const points = wireAnchors(start, end, bends);
  const point = { x, y };
  let segment = 0;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (let index = 0; index < points.length - 1; index += 1) {
    const distance = distanceToSegment(point, points[index], points[index + 1]);
    if (distance < bestDistance) {
      bestDistance = distance;
      segment = index;
    }
  }
  const bend: WireBend = { id: nextBendId(), x: snappedX, y: snappedY };
  const nextBends = [...bends];
  nextBends.splice(segment, 0, bend);
  return { wire: { ...wire, bends: nextBends }, bend };
}

export function moveWireBend(
  wire: CircuitWire,
  bendId: string,
  x: number,
  y: number,
  snap = false,
): CircuitWire {
  const nextX = snap ? snapWirePoint(x) : x;
  const nextY = snap ? snapWirePoint(y) : y;
  return {
    ...wire,
    bends: (wire.bends || []).map((bend) =>
      bend.id === bendId ? { ...bend, x: nextX, y: nextY } : bend,
    ),
  };
}

export function removeWireBend(wire: CircuitWire, bendId: string): CircuitWire {
  return {
    ...wire,
    bends: (wire.bends || []).filter((bend) => bend.id !== bendId),
  };
}

export function addWireBendAtMidpoint(
  wire: CircuitWire,
  start: Point,
  end: Point,
): { wire: CircuitWire; bend: WireBend } {
  const bends = wire.bends || [];
  if (bends.length >= MAX_WIRE_BENDS) {
    return { wire, bend: bends[bends.length - 1] };
  }
  const midpoint = wireMidpoint(start, end, bends);
  const bend: WireBend = {
    id: nextBendId(),
    x: snapWirePoint(midpoint.x),
    y: snapWirePoint(midpoint.y),
  };
  return { wire: { ...wire, bends: [...bends, bend] }, bend };
}

export function findWireEndpoint(
  components: CircuitComponent[],
  wire: CircuitWire,
): { start: PositionedPort | null; end: PositionedPort | null } {
  return {
    start: portPosition(components, wire.from),
    end: portPosition(components, wire.to),
  };
}

export function normalizeCircuitState(circuit: CircuitState): CircuitState {
  const components: CircuitComponent[] = circuit.components.map((component) => {
    const properties = componentProperties(component);
    if (component.kind === 'breadboard') {
      return {
        ...component,
        properties,
        holes: materializeBreadboardHoles(properties, component.holes),
      };
    }
    const { holes: _discardedHoles, ...cleanComponent } = component;
    return { ...cleanComponent, properties };
  });
  const byId = new Map(components.map((component) => [component.id, component]));
  const componentBoard = new Map<string, string>();
  const seenPins = new Set<string>();
  for (const component of components) {
    if (component.kind !== 'breadboard' || !component.holes) {
      continue;
    }
    for (const hole of component.holes) {
      const occupant = hole.occupant;
      if (!occupant) {
        continue;
      }
      const target = byId.get(occupant.componentId);
      let valid = Boolean(target && isMountableComponentKind(target.kind));
      if (valid && target) {
        const validPins = Object.keys(
          componentDefinition(target.kind, target.properties, target.hardware).ports,
        );
        if (!validPins.includes(occupant.portId)) {
          valid = false;
        }
      }
      if (valid) {
        const mountedOn = componentBoard.get(occupant.componentId);
        if (mountedOn !== undefined && mountedOn !== component.id) {
          valid = false;
        }
        const pinKey = `${occupant.componentId}:${occupant.portId}`;
        if (seenPins.has(pinKey)) {
          valid = false;
        }
        if (valid) {
          componentBoard.set(occupant.componentId, component.id);
          seenPins.add(pinKey);
        }
      }
      if (!valid) {
        hole.occupant = null;
      } else if (hole.occupant) {
        hole.occupant = { ...hole.occupant };
      }
    }
  }
  return {
    components,
    wires: circuit.wires.map((wire) => ({
      ...wire,
      from: canonicalEndpoint(components, wire.from),
      to: canonicalEndpoint(components, wire.to),
      bends: (wire.bends || []).slice(0, MAX_WIRE_BENDS).map((bend) => ({ ...bend })),
    })),
  };
}

export function updateWidgetProperties(
  component: CircuitComponent,
  patch: Partial<WidgetProperties> & { label?: string; hardware?: string },
): CircuitComponent {
  const { label, hardware, ...propertyPatch } = patch;
  const properties: WidgetProperties = {
    ...componentProperties(component),
    ...propertyPatch,
  };
  let nextLabel = label !== undefined ? label : component.label;
  if (
    propertyPatch.resistanceOhm !== undefined &&
    autoDerivedLabel(component.kind, component.label)
  ) {
    nextLabel = formatResistance(properties.resistanceOhm || 220);
  }
  if (propertyPatch.voltage !== undefined && autoDerivedLabel(component.kind, component.label)) {
    nextLabel = formatVoltage(properties.voltage || 3.3);
  }
  if (hardware !== undefined && autoDerivedLabel(component.kind, component.label)) {
    nextLabel = widgetLabelForHardware(hardware);
  }
  return {
    ...component,
    label: nextLabel,
    hardware: hardware !== undefined ? hardware : component.hardware,
    properties,
    ...(component.kind === 'breadboard'
      ? { holes: materializeBreadboardHoles(properties, component.holes) }
      : {}),
  };
}

export function validateProjectShape(value: unknown): value is SimulatorProject {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const record = value as Record<string, unknown>;
  return (
    typeof record.name === 'string' &&
    typeof record.hardware === 'string' &&
    typeof record.firmwareVersion === 'string' &&
    record.language === 'c' &&
    typeof record.code === 'string' &&
    Array.isArray(record.components) &&
    Array.isArray(record.wires)
  );
}
