import { hardwareLabel } from '../lib/format';
import type {
  BoardColor,
  BreadboardColor,
  CircuitComponent,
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
      return { breadboardColor: 'white' };
    case 'resistor':
      return { resistanceOhm: 220 };
    case 'power':
      return { voltage: 3.3 };
    default:
      return {};
  }
}

export function componentProperties(component: CircuitComponent): WidgetProperties {
  return { ...defaultWidgetProperties(component.kind), ...component.properties };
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

const DEFINITIONS: Record<ComponentKind, ComponentDefinition> = {
  breadboard: {
    width: 320,
    height: 140,
    ports: {
      a1: { x: 42, y: 46, label: 'A1' },
      a2: { x: 100, y: 46, label: 'A2' },
      a3: { x: 158, y: 46, label: 'A3' },
      a4: { x: 216, y: 46, label: 'A4' },
      a5: { x: 274, y: 46, label: 'A5' },
      b1: { x: 42, y: 94, label: 'B1' },
      b2: { x: 100, y: 94, label: 'B2' },
      b3: { x: 158, y: 94, label: 'B3' },
      b4: { x: 216, y: 94, label: 'B4' },
      b5: { x: 274, y: 94, label: 'B5' },
    },
  },
  board: {
    width: 220,
    height: 150,
    ports: {
      '3V3': { x: 0, y: 35, label: '3V3' },
      GND: { x: 0, y: 65, label: 'GND' },
      D1: { x: 0, y: 95, label: 'D1' },
      D2: { x: 0, y: 125, label: 'D2' },
      A0: { x: 220, y: 35, label: 'A0' },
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
    width: 110,
    height: 40,
    ports: {
      p1: { x: 0, y: 20, label: '1' },
      p2: { x: 110, y: 20, label: '2' },
    },
  },
  pushbutton: {
    width: 80,
    height: 70,
    ports: {
      p1: { x: 20, y: 66, label: '1' },
      p2: { x: 60, y: 66, label: '2' },
    },
  },
  power: {
    width: 90,
    height: 80,
    ports: {
      minus: { x: 25, y: 74, label: '-' },
      plus: { x: 65, y: 74, label: '+' },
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

export function componentDefinition(kind: ComponentKind): ComponentDefinition {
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
      description: 'Resistenza con valore in ohm',
      propertyHint: 'Valore Ω, nome',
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

export function componentPorts(component: CircuitComponent): PositionedPort[] {
  const definition = componentDefinition(component.kind);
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
  return (
    componentPorts(component).find((port) => port.portId === endpoint.portId) || null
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
  const connect = (a: WireEndpoint, b: WireEndpoint) => graph.union(portKey(a), portKey(b));
  for (const wire of circuit.wires) {
    connect(wire.from, wire.to);
  }
  for (const component of circuit.components) {
    if (component.kind === 'breadboard') {
      const top = ['a1', 'a2', 'a3', 'a4', 'a5'];
      const bottom = ['b1', 'b2', 'b3', 'b4', 'b5'];
      for (const row of [top, bottom]) {
        for (let index = 1; index < row.length; index += 1) {
          connect(
            { componentId: component.id, portId: row[0] },
            { componentId: component.id, portId: row[index] },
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
        positive: { componentId: component.id, portId: '3V3' },
        negative: { componentId: component.id, portId: 'GND' },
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

export function defaultStarterCircuit(): CircuitState {
  return {
    components: [
      {
        id: 'board-1',
        kind: 'board',
        x: 70,
        y: 90,
        rotation: 0,
        label: 'ESP8266',
        hardware: 'ESP8266',
        properties: {},
      },
      {
        id: 'breadboard-1',
        kind: 'breadboard',
        x: 380,
        y: 100,
        rotation: 0,
        label: 'Breadboard',
        properties: { breadboardColor: 'white' },
      },
      {
        id: 'resistor-1',
        kind: 'resistor',
        x: 760,
        y: 120,
        rotation: 0,
        label: '220 Ω',
        properties: { resistanceOhm: 220 },
      },
      {
        id: 'led-1',
        kind: 'led',
        x: 950,
        y: 100,
        rotation: 0,
        label: 'LED',
        properties: { color: 'red' },
      },
      {
        id: 'button-1',
        kind: 'pushbutton',
        x: 480,
        y: 340,
        rotation: 0,
        label: 'Pulsante',
        pressed: false,
        properties: { color: 'red', contactType: 'NO' },
      },
    ],
    wires: [
      {
        id: 'wire-1',
        from: { componentId: 'board-1', portId: '3V3' },
        to: { componentId: 'resistor-1', portId: 'p1' },
        color: '#dc2626',
      },
      {
        id: 'wire-2',
        from: { componentId: 'resistor-1', portId: 'p2' },
        to: { componentId: 'led-1', portId: 'a' },
        color: '#f59e0b',
      },
      {
        id: 'wire-3',
        from: { componentId: 'led-1', portId: 'k' },
        to: { componentId: 'board-1', portId: 'GND' },
        color: '#16a34a',
      },
      {
        id: 'wire-4',
        from: { componentId: 'button-1', portId: 'p1' },
        to: { componentId: 'board-1', portId: 'D1' },
        color: '#0b5cad',
      },
      {
        id: 'wire-5',
        from: { componentId: 'button-1', portId: 'p2' },
        to: { componentId: 'board-1', portId: 'GND' },
        color: '#16a34a',
      },
    ],
  };
}

export function createDefaultProject(template?: SimulatorTemplate): SimulatorProject {
  return {
    name: 'Progetto simulatore',
    hardware: template?.hardware || 'ESP8266',
    firmwareVersion: template?.firmware_version || '1.0.0',
    language: template?.language || 'cpp',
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
  const dx = Math.max(40, Math.abs(end.x - start.x) * 0.45);
  return {
    cp1: { x: start.x + dx, y: start.y },
    cp2: { x: end.x - dx, y: end.y },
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

export function insertWireBend(
  wire: CircuitWire,
  start: Point,
  end: Point,
  x: number,
  y: number,
): { wire: CircuitWire; bend: WireBend } {
  const bends = wire.bends || [];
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
  const bend: WireBend = { id: nextBendId(), x, y };
  const nextBends = [...bends];
  nextBends.splice(segment, 0, bend);
  return { wire: { ...wire, bends: nextBends }, bend };
}

export function moveWireBend(
  wire: CircuitWire,
  bendId: string,
  x: number,
  y: number,
): CircuitWire {
  return {
    ...wire,
    bends: (wire.bends || []).map((bend) =>
      bend.id === bendId ? { ...bend, x, y } : bend,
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
  const midpoint = wireMidpoint(start, end, wire.bends || []);
  const bend: WireBend = {
    id: nextBendId(),
    x: Math.round(midpoint.x / 5) * 5,
    y: Math.round(midpoint.y / 5) * 5,
  };
  return { wire: { ...wire, bends: [...(wire.bends || []), bend] }, bend };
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
  return {
    components: circuit.components.map((component) => ({
      ...component,
      properties: componentProperties(component),
    })),
    wires: circuit.wires.map((wire) => ({
      ...wire,
      bends: (wire.bends || []).map((bend) => ({ ...bend })),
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
    (record.language === 'cpp' || record.language === 'python') &&
    typeof record.code === 'string' &&
    Array.isArray(record.components) &&
    Array.isArray(record.wires)
  );
}
