import { hardwareLabel } from '../lib/format';
import type {
  CircuitComponent,
  CircuitState,
  CircuitWire,
  ComponentKind,
  SimulatorProject,
  SimulatorTemplate,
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

const WIRE_COLORS = ['#0b5cad', '#dc2626', '#16a34a', '#f59e0b', '#7c3aed', '#0891b2'];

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
    },
    ...uniqueBoards.map((code) => ({
      key: `board:${code}`,
      kind: 'board' as const,
      label: `Board ${hardwareLabel(code)}`,
      description: `Board hardware ${code}`,
      hardware: code,
    })),
    { key: 'led', kind: 'led', label: 'LED', description: 'Diodo LED con anodo e catodo' },
    {
      key: 'resistor',
      kind: 'resistor',
      label: 'Resistenza',
      description: 'Resistenza 220 Ω',
    },
    {
      key: 'pushbutton',
      kind: 'pushbutton',
      label: 'Pulsante',
      description: 'Pulsante normalmente aperto',
    },
    {
      key: 'power',
      kind: 'power',
      label: 'Alimentazione',
      description: 'Generatore 3.3 V con + e -',
    },
  ];
}

export function createComponentFromPalette(
  item: PaletteItem,
  x: number,
  y: number,
): CircuitComponent {
  return {
    id: nextComponentId(item.kind),
    kind: item.kind,
    x: Math.round(x / 10) * 10,
    y: Math.round(y / 10) * 10,
    rotation: 0,
    label: item.kind === 'board' ? item.hardware : item.label,
    hardware: item.hardware,
    pressed: item.kind === 'pushbutton' ? false : undefined,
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
    } else if (component.kind === 'resistor' && includeResistors) {
      connect(
        { componentId: component.id, portId: 'p1' },
        { componentId: component.id, portId: 'p2' },
      );
    } else if (component.kind === 'pushbutton' && component.pressed) {
      connect(
        { componentId: component.id, portId: 'p1' },
        { componentId: component.id, portId: 'p2' },
      );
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
      },
      {
        id: 'breadboard-1',
        kind: 'breadboard',
        x: 380,
        y: 100,
        rotation: 0,
        label: 'Breadboard',
      },
      {
        id: 'resistor-1',
        kind: 'resistor',
        x: 760,
        y: 120,
        rotation: 0,
        label: '220 Ω',
      },
      {
        id: 'led-1',
        kind: 'led',
        x: 950,
        y: 100,
        rotation: 0,
        label: 'LED',
      },
      {
        id: 'button-1',
        kind: 'pushbutton',
        x: 480,
        y: 340,
        rotation: 0,
        label: 'Pulsante',
        pressed: false,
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

export function wirePath(start: { x: number; y: number }, end: { x: number; y: number }): string {
  const dx = Math.max(40, Math.abs(end.x - start.x) * 0.45);
  return `M ${start.x} ${start.y} C ${start.x + dx} ${start.y}, ${end.x - dx} ${end.y}, ${end.x} ${end.y}`;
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
