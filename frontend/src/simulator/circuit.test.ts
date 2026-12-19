import { describe, expect, it } from 'vitest';
import {
  BOARD_COLOR_OPTIONS,
  BREADBOARD_COLOR_OPTIONS,
  WIDGET_COLOR_OPTIONS,
  WIRE_COLOR_OPTIONS,
  ESP8266_PINS,
  addWireBendAtMidpoint,
  autoSeatComponent,
  breadboardBaseGeometry,
  breadboardMoveGroupIds,
  breadboardPinCount,
  breadboardPinGroups,
  breadboardGeometry,
  breadboardHoles,
  componentDefinition,
  componentMount,
  componentPorts,
  componentProperties,
  createComponentFromPalette,
  defaultStarterCircuit,
  defaultWidgetProperties,
  holeById,
  insertWireBend,
  migrateLegacyStarterCircuit,
  mountedComponentIds,
  moveWireBend,
  normalizeCircuitState,
  paletteItems,
  removeWireBend,
  replaceWireEndpoint,
  resistorColorBands,
  resolvePortId,
  seatComponent,
  simulateCircuit,
  snapWirePoint,
  unseatComponent,
  updateWidgetProperties,
  validateProjectShape,
  wireColorLabel,
  wireMidpoint,
  wirePath,
  wireSegmentMidpoints,
} from './circuit';
import type { CircuitComponent, CircuitState, CircuitWire } from './types';

describe('circuit simulator solver', () => {
  it('starts with the starter LED off and toggles it through the pushbutton', () => {
    const circuit = defaultStarterCircuit();
    const idle = simulateCircuit(circuit);
    expect(idle.powered).toBe(false);
    expect(idle.shortCircuit).toBe(false);
    expect(idle.warnings).toEqual([]);
    expect(idle.litLeds['led-1']).toBe(false);
    circuit.components = circuit.components.map((component) =>
      component.id === 'button-1' ? { ...component, pressed: true } : component,
    );
    const pressed = simulateCircuit(circuit);
    expect(pressed.powered).toBe(true);
    expect(pressed.shortCircuit).toBe(false);
    expect(pressed.warnings).toEqual([]);
    expect(pressed.litLeds['led-1']).toBe(true);
    circuit.components = circuit.components.map((component) =>
      component.id === 'button-1' ? { ...component, pressed: false } : component,
    );
    expect(simulateCircuit(circuit).litLeds['led-1']).toBe(false);
  });

  it('turns the LED off when the return wire is removed', () => {
    const circuit = defaultStarterCircuit();
    circuit.components = circuit.components.map((component) =>
      component.id === 'button-1' ? { ...component, pressed: true } : component,
    );
    expect(simulateCircuit(circuit).litLeds['led-1']).toBe(true);
    circuit.wires = circuit.wires.filter((wire) => wire.id !== 'wire-4');
    const simulation = simulateCircuit(circuit);
    expect(simulation.powered).toBe(false);
    expect(simulation.litLeds['led-1']).toBe(false);
  });

  it('warns when an LED is wired without a resistor', () => {
    const circuit: CircuitState = {
      components: [
        { id: 'board', kind: 'board', x: 0, y: 0, rotation: 0, hardware: 'ESP8266' },
        { id: 'led', kind: 'led', x: 200, y: 0, rotation: 0 },
      ],
      wires: [
        {
          id: 'w1',
          from: { componentId: 'board', portId: '3V3' },
          to: { componentId: 'led', portId: 'a' },
          color: '#000',
        },
        {
          id: 'w2',
          from: { componentId: 'led', portId: 'k' },
          to: { componentId: 'board', portId: 'GND' },
          color: '#000',
        },
      ],
    };
    const simulation = simulateCircuit(circuit);
    expect(simulation.litLeds.led).toBe(true);
    expect(simulation.warnings.join(' ')).toMatch(/senza resistenza/i);
  });

  it('detects a short circuit between supply and ground', () => {
    const circuit: CircuitState = {
      components: [
        { id: 'board', kind: 'board', x: 0, y: 0, rotation: 0, hardware: 'ESP8266' },
      ],
      wires: [
        {
          id: 'short',
          from: { componentId: 'board', portId: '3V3' },
          to: { componentId: 'board', portId: 'GND' },
          color: '#000',
        },
      ],
    };
    const simulation = simulateCircuit(circuit);
    expect(simulation.shortCircuit).toBe(true);
    expect(simulation.warnings.join(' ')).toMatch(/Cortocircuito/i);
    expect(simulation.powered).toBe(false);
  });

  it('closes the circuit only while the pushbutton is pressed', () => {
    const circuit: CircuitState = {
      components: [
        { id: 'power', kind: 'power', x: 0, y: 0, rotation: 0 },
        { id: 'resistor', kind: 'resistor', x: 100, y: 0, rotation: 0 },
        { id: 'button', kind: 'pushbutton', x: 200, y: 0, rotation: 0, pressed: false },
        { id: 'led', kind: 'led', x: 300, y: 0, rotation: 0 },
      ],
      wires: [
        {
          id: 'w1',
          from: { componentId: 'power', portId: 'plus' },
          to: { componentId: 'resistor', portId: 'p1' },
          color: '#000',
        },
        {
          id: 'w2',
          from: { componentId: 'resistor', portId: 'p2' },
          to: { componentId: 'button', portId: 'p1' },
          color: '#000',
        },
        {
          id: 'w3',
          from: { componentId: 'button', portId: 'p2' },
          to: { componentId: 'led', portId: 'a' },
          color: '#000',
        },
        {
          id: 'w4',
          from: { componentId: 'led', portId: 'k' },
          to: { componentId: 'power', portId: 'minus' },
          color: '#000',
        },
      ],
    };
    expect(simulateCircuit(circuit).litLeds.led).toBe(false);
    circuit.components = circuit.components.map((component) =>
      component.id === 'button' ? { ...component, pressed: true } : component,
    );
    expect(simulateCircuit(circuit).litLeds.led).toBe(true);
  });

  it('rotates port coordinates with the component', () => {
    const port = componentPorts({
      id: 'board',
      kind: 'board',
      x: 0,
      y: 0,
      rotation: 180,
      hardware: 'ESP8266',
    }).find((item) => item.portId === 'GND1');
    expect(port).toBeDefined();
    expect(port?.x).toBe(222);
    expect(port?.y).toBeCloseTo(131);
  });

  it('exposes the full 10x30 breadboard pin model and presets', () => {
    expect(breadboardPinCount(10, 30)).toBe(400);
    expect(breadboardPinCount(10, 17)).toBe(270);
    expect(breadboardPinCount(10, 63)).toBe(730);
    const base = breadboardBaseGeometry(10, 30);
    const keys = Object.keys(base.ports);
    expect(keys).toHaveLength(400);
    expect(base.ports.A1).toBeDefined();
    expect(base.ports.J30).toBeDefined();
    expect(base.ports['T+25']).toBeDefined();
    expect(base.ports['B-1']).toBeDefined();
    expect(keys).toContain('A30');
    expect(keys).toContain('J1');
    expect(breadboardPinGroups(10, 30)).toHaveLength(14);
    expect(breadboardPinGroups(10, 30)[0].pins).toHaveLength(30);
    const vertical = breadboardGeometry({
      ...defaultWidgetProperties('breadboard'),
      rows: 10,
      columns: 30,
      orientation: 'vertical',
    });
    const horizontal = breadboardGeometry(defaultWidgetProperties('breadboard'));
    expect(vertical.width).toBe(horizontal.height);
    expect(vertical.height).toBe(horizontal.width);
  });

  it('exposes the complete 30-pin ESP8266 pinout with aliases and legacy aliases', () => {
    expect(ESP8266_PINS).toHaveLength(30);
    expect(new Set(ESP8266_PINS.map((pin) => pin.key)).size).toBe(30);
    const definition = componentDefinition('board', {}, 'ESP8266');
    expect(Object.keys(definition.ports)).toHaveLength(30);
    for (const key of ['D4', 'D8', 'A0', 'RX', 'TX', 'GND1', 'GND4', '3V3_1', '3V3_3', 'RSV1', 'VIN']) {
      expect(definition.ports[key]).toBeDefined();
    }
    expect(definition.ports.D4.title).toBe('D4 · GPIO2');
    expect(resolvePortId({ id: 'b', kind: 'board', x: 0, y: 0, rotation: 0, hardware: 'ESP8266' }, '3V3')).toBe('3V3_1');
    expect(resolvePortId({ id: 'b', kind: 'board', x: 0, y: 0, rotation: 0, hardware: 'ESP8266' }, 'GND')).toBe('GND1');
    expect(resolvePortId({ id: 'bb', kind: 'breadboard', x: 0, y: 0, rotation: 0 }, 'a1')).toBe('A1');
  });

  it('offers catalog boards in the palette and validates stored projects', () => {
    const palette = paletteItems(['ESP32_C3', 'ESP8266']);
    expect(palette.some((item) => item.kind === 'board' && item.hardware === 'ESP32_C3')).toBe(true);
    expect(palette.some((item) => item.kind === 'led')).toBe(true);
    expect(palette.some((item) => item.kind === 'breadboard')).toBe(true);
    expect(
      validateProjectShape({
        name: 'p',
        hardware: 'ESP8266',
        firmwareVersion: '1.0.0',
        language: 'c',
        code: 'static const char ROBOTFILE_YAML[] = "robotfile: \\"1\\"";',
        components: [],
        wires: [],
      }),
    ).toBe(true);
    expect(validateProjectShape({ name: 'p' })).toBe(false);
  });
});


describe('palette widgets and properties', () => {
  it('creates every palette item as a widget with default editable properties', () => {
    const palette = paletteItems(['ESP32_C3', 'ESP8266', 'RPI_PICO']);
    expect(palette.length).toBeGreaterThanOrEqual(8);
    for (const item of palette) {
      expect(item.propertyHint.length).toBeGreaterThan(0);
      const component = createComponentFromPalette(item, 100, 100);
      expect(component.properties).toEqual(defaultWidgetProperties(item.kind));
      expect(component.label).toBeTruthy();
    }
    const led = createComponentFromPalette(
      palette.find((item) => item.kind === 'led')!,
      100,
      100,
    );
    expect(led.properties).toEqual({ color: 'red' });
    expect(WIDGET_COLOR_OPTIONS.map((option) => option.label)).toEqual([
      'Rosso',
      'Verde',
      'Blu',
      'Giallo',
      'Bianco',
    ]);
    expect(BREADBOARD_COLOR_OPTIONS.map((option) => option.id)).toEqual([
      'white',
      'black',
      'blue',
    ]);
    expect(BOARD_COLOR_OPTIONS.map((option) => option.id)).toEqual([
      'blue',
      'green',
      'black',
    ]);
  });

  it('fills default properties on old stored components without losing custom data', () => {
    const normalized = normalizeCircuitState({
      components: [{ id: 'led-old', kind: 'led', x: 0, y: 0, rotation: 0, label: 'LED' }],
      wires: [],
    });
    expect(componentProperties(normalized.components[0])).toEqual({ color: 'red' });
  });

  it('updates properties and auto-derived labels while preserving custom names', () => {
    const resistor = createComponentFromPalette(
      paletteItems().find((item) => item.kind === 'resistor')!,
      0,
      0,
    );
    const changed = updateWidgetProperties(resistor, { resistanceOhm: 1000 });
    expect(changed.properties?.resistanceOhm).toBe(1000);
    expect(changed.label).toBe('1 kΩ');

    const custom = updateWidgetProperties(changed, { label: 'R pull-up' });
    const changedAgain = updateWidgetProperties(custom, { resistanceOhm: 330 });
    expect(changedAgain.label).toBe('R pull-up');
    expect(changedAgain.properties?.resistanceOhm).toBe(330);

    const power = createComponentFromPalette(
      paletteItems().find((item) => item.kind === 'power')!,
      0,
      0,
    );
    const atFive = updateWidgetProperties(power, { voltage: 5 });
    expect(atFive.label).toBe('5 V');
    expect(atFive.properties?.voltage).toBe(5);

    const led = createComponentFromPalette(
      paletteItems().find((item) => item.kind === 'led')!,
      0,
      0,
    );
    expect(updateWidgetProperties(led, { color: 'blue' }).properties?.color).toBe('blue');
  });

  it('supports normally-closed pushbutton and invalid resistor warnings', () => {
    const circuit: CircuitState = {
      components: [
        { id: 'power', kind: 'power', x: 0, y: 0, rotation: 0, properties: { voltage: 3.3 } },
        {
          id: 'button',
          kind: 'pushbutton',
          x: 100,
          y: 0,
          rotation: 0,
          pressed: false,
          properties: { color: 'green', contactType: 'NC' },
        },
        { id: 'led', kind: 'led', x: 200, y: 0, rotation: 0, properties: { color: 'blue' } },
      ],
      wires: [
        {
          id: 'w1',
          from: { componentId: 'power', portId: 'plus' },
          to: { componentId: 'button', portId: 'p1' },
          color: '#000',
        },
        {
          id: 'w2',
          from: { componentId: 'button', portId: 'p2' },
          to: { componentId: 'led', portId: 'a' },
          color: '#000',
        },
        {
          id: 'w3',
          from: { componentId: 'led', portId: 'k' },
          to: { componentId: 'power', portId: 'minus' },
          color: '#000',
        },
      ],
    };
    expect(simulateCircuit(circuit).litLeds.led).toBe(true);
    const pressed: CircuitState = {
      ...circuit,
      components: circuit.components.map((component) =>
        component.id === 'button' ? { ...component, pressed: true } : component,
      ),
    };
    expect(simulateCircuit(pressed).litLeds.led).toBe(false);

    const brokenResistor: CircuitState = {
      ...circuit,
      components: [
        ...circuit.components,
        {
          id: 'resistor',
          kind: 'resistor',
          x: 0,
          y: 100,
          rotation: 0,
          properties: { resistanceOhm: 0 },
        },
      ],
    };
    expect(simulateCircuit(brokenResistor).warnings.join(' ')).toMatch(/Resistenza non valida/i);
  });
});


describe('elastic wires and bends', () => {
  const wire = () => ({
    id: 'wire-test',
    from: { componentId: 'a', portId: 'p1' },
    to: { componentId: 'b', portId: 'p2' },
    color: '#0b5cad',
  });

  it('builds curved paths through bend points and computes a midpoint handle', () => {
    const start = { x: 0, y: 0 };
    const end = { x: 200, y: 0 };
    const straight = wirePath(start, end);
    expect(straight).toContain('C ');
    const bend = { id: 'bend-1', x: 100, y: 120 };
    const bent = wirePath(start, end, [bend]);
    expect(bent).not.toBe(straight);
    expect((bent.match(/ C /g) || []).length).toBe(2);
    expect(bent).toContain('100 120');

    const midpoint = wireMidpoint(start, end, [bend]);
    expect(midpoint.x).toBeGreaterThan(0);
    expect(midpoint.x).toBeLessThan(200);
    expect(midpoint.y).toBeGreaterThan(0);
  });

  it('inserts bends in the nearest wire segment, moves and removes them', () => {
    const start = { x: 0, y: 0 };
    const end = { x: 200, y: 0 };
    const first = insertWireBend(wire(), start, end, 50, 0);
    expect(first.wire.bends).toHaveLength(1);
    expect(first.wire.bends?.[0]).toMatchObject({ x: 48, y: 0 });

    const startMoved = { x: 0, y: 0 };
    const endMoved = { x: 200, y: 0 };
    const second = insertWireBend(
      first.wire,
      startMoved,
      endMoved,
      150,
      10,
    );
    expect(second.wire.bends).toHaveLength(2);
    expect(second.wire.bends?.[0].x).toBe(48);
    expect(second.wire.bends?.[1].x).toBe(152);

    const moved = moveWireBend(second.wire, second.bend.id, 165, 40);
    expect(moved.bends?.[1]).toMatchObject({ x: 165, y: 40 });
    const removed = removeWireBend(moved, second.bend.id);
    expect(removed.bends).toHaveLength(1);
    expect(removed.bends?.[0].x).toBe(48);
    expect(removeWireBend(removed, first.bend.id).bends).toEqual([]);
  });

  it('adds a bend at the wire midpoint for the inspector button', () => {
    const start = { x: 0, y: 0 };
    const end = { x: 200, y: 100 };
    const added = addWireBendAtMidpoint(wire(), start, end);
    const expected = wireMidpoint(start, end);
    expect(added.wire.bends).toHaveLength(1);
    expect(added.bend.x).toBe(snapWirePoint(expected.x));
    expect(added.bend.y).toBe(snapWirePoint(expected.y));
    expect(WIRE_COLOR_OPTIONS.map((option) => option.label)).toEqual([
      'Blu',
      'Rosso',
      'Verde',
      'Giallo',
      'Viola',
      'Azzurro',
    ]);
    expect(wireColorLabel('#dc2626')).toBe('Rosso');
    expect(wireColorLabel('#123456')).toBe('Personalizzato');
  });
});


describe('flexible jumper wires', () => {
  const makeWire = (): CircuitWire => ({
    id: 'wire-test',
    from: { componentId: 'a', portId: 'p1' },
    to: { componentId: 'b', portId: 'p1' },
    color: '#0b5cad',
  });

  it('draws a natural sag curve without bends and exposes segment handles', () => {
    const start = { x: 0, y: 0 };
    const end = { x: 200, y: 0 };
    const path = wirePath(start, end);
    expect(path).toMatch(/ C /);
    expect(wireMidpoint(start, end).y).toBeGreaterThan(0);
    const withBend = insertWireBend(makeWire(), start, end, 100, 60).wire;
    expect(wireSegmentMidpoints(start, end, withBend.bends || [])).toHaveLength(2);
    expect(wireSegmentMidpoints(start, end, [])).toHaveLength(1);
  });

  it('caps bends at 4 and re-plugs endpoints keeping bends', () => {
    const start = { x: 0, y: 0 };
    const end = { x: 200, y: 0 };
    let current = makeWire();
    for (let i = 0; i < 6; i += 1) {
      current = insertWireBend(current, start, end, 20 + i * 30, 30 + i * 10).wire;
    }
    expect(current.bends).toHaveLength(4);
    expect(addWireBendAtMidpoint(current, start, end).wire.bends).toHaveLength(4);
    const endpoint = { componentId: 'led-2', portId: 'a' };
    const moved = replaceWireEndpoint(current, 'to', endpoint);
    expect(moved.to).toEqual(endpoint);
    expect(moved.bends).toEqual(current.bends);
  });
});


describe('compact starter circuit layout', () => {
  it('mounts resistor, pushbutton and LED in breadboard row C holes with aligned pins and clean wires', () => {
    const circuit = defaultStarterCircuit();
    const byId = (id: string) => {
      const component = circuit.components.find((item) => item.id === id);
      if (!component) {
        throw new Error(`missing ${id}`);
      }
      return component;
    };
    expect(byId('board-1')).toMatchObject({ x: 32, y: 112 });
    expect(byId('breadboard-1')).toMatchObject({ x: 336, y: 300 });
    expect(byId('resistor-1')).toMatchObject({ x: 415, y: 366 });
    expect(byId('button-1')).toMatchObject({ x: 545, y: 320 });
    expect(byId('led-1')).toMatchObject({ x: 635, y: 300 });

    const breadboard = byId('breadboard-1');
    expect(mountedComponentIds(breadboard)).toEqual([
      'resistor-1',
      'button-1',
      'led-1',
    ]);
    const expectedSeats: Array<[string, string, string]> = [
      ['resistor-1', 'p1', 'C4'],
      ['resistor-1', 'p2', 'C11'],
      ['button-1', 'p1', 'C14'],
      ['button-1', 'p2', 'C17'],
      ['led-1', 'a', 'C20'],
      ['led-1', 'k', 'C22'],
    ];
    const boardPorts = componentPorts(breadboard);
    for (const [componentId, portId, holeId] of expectedSeats) {
      expect(holeById(breadboard, holeId)?.occupant).toEqual({
        componentId,
        portId,
      });
      const pin = componentPorts(byId(componentId)).find((port) => port.portId === portId);
      const hole = boardPorts.find((port) => port.portId === holeId);
      expect(pin).toBeDefined();
      expect(hole).toBeDefined();
      expect(pin?.x).toBeCloseTo(hole?.x ?? -1, 5);
      expect(pin?.y).toBeCloseTo(hole?.y ?? -1, 5);
    }

    const boardBox = (component: CircuitComponent) => {
      const definition = componentDefinition(
        component.kind,
        component.properties,
        component.hardware,
      );
      return {
        id: component.id,
        left: component.x,
        top: component.y,
        right: component.x + definition.width,
        bottom: component.y + definition.height,
      };
    };
    const breadboardBox = boardBox(breadboard);
    const freeBoxes = circuit.components
      .filter((component) => component.id !== 'breadboard-1')
      .map(boardBox);
    for (let i = 0; i < freeBoxes.length; i += 1) {
      for (let j = i + 1; j < freeBoxes.length; j += 1) {
        const a = freeBoxes[i];
        const b = freeBoxes[j];
        const overlaps =
          a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
        expect(overlaps, `${a.id} overlaps ${b.id}`).toBe(false);
      }
    }
    for (const id of ['resistor-1', 'button-1', 'led-1']) {
      const box = boardBox(byId(id));
      expect(box.left).toBeGreaterThanOrEqual(breadboardBox.left);
      expect(box.right).toBeLessThanOrEqual(breadboardBox.right);
      expect(box.top).toBeGreaterThanOrEqual(breadboardBox.top);
      expect(box.bottom).toBeLessThanOrEqual(breadboardBox.bottom);
    }

    expect(circuit.wires.map((wire) => wire.id)).toEqual([
      'wire-1',
      'wire-2',
      'wire-3',
      'wire-4',
      'wire-5',
    ]);
    expect(circuit.wires[0]).toMatchObject({
      from: { componentId: 'board-1', portId: '3V3_2' },
      to: { componentId: 'resistor-1', portId: 'p1' },
    });
    expect(circuit.wires[3]).toMatchObject({
      from: { componentId: 'led-1', portId: 'k' },
      to: { componentId: 'breadboard-1', portId: 'T-15' },
    });
    expect(circuit.wires[4]).toMatchObject({
      from: { componentId: 'breadboard-1', portId: 'T-1' },
      to: { componentId: 'board-1', portId: 'GND3' },
    });
    expect(simulateCircuit(circuit).litLeds['led-1']).toBe(false);
    const pressed = {
      ...circuit,
      components: circuit.components.map((component) =>
        component.id === 'button-1' ? { ...component, pressed: true } : component,
      ),
    };
    expect(simulateCircuit(pressed).litLeds['led-1']).toBe(true);
  });

  it('keeps the mounted starter idempotent and preserves custom changes', () => {
    const starter = defaultStarterCircuit();
    expect(migrateLegacyStarterCircuit(starter)).toBe(starter);
    const moved = {
      ...starter,
      components: starter.components.map((component) =>
        component.id === 'board-1' ? { ...component, x: 48 } : component,
      ),
    };
    expect(migrateLegacyStarterCircuit(moved)).toBe(moved);
    const unseatedBoard = starter.components.find((component) => component.id === 'breadboard-1')!;
    const unseated = {
      ...starter,
      components: starter.components.map((component) =>
        component.id === 'breadboard-1'
          ? {
              ...component,
              holes: breadboardHoles(unseatedBoard).map((hole) => ({
                ...hole,
                occupant: null,
              })),
            }
          : component,
      ),
    };
    expect(migrateLegacyStarterCircuit(unseated)).toBe(unseated);
  });

  it('migrates the previous spacious series starter layout and keeps custom extras', () => {
    const existing = defaultStarterCircuit();
    existing.components = existing.components.map((component) => {
      const oldPositions: Record<string, { x: number; y: number }> = {
        'board-1': { x: 30, y: 70 },
        'breadboard-1': { x: 300, y: 70 },
        'resistor-1': { x: 850, y: 180 },
        'led-1': { x: 1040, y: 160 },
        'button-1': { x: 520, y: 430 },
      };
      return oldPositions[component.id]
        ? { ...component, ...oldPositions[component.id] }
        : component;
    });
    existing.components.push({
      id: 'led-extra',
      kind: 'led',
      x: 900,
      y: 520,
      rotation: 0,
      label: 'LED extra',
      properties: { color: 'blue' },
    });
    existing.wires = [
      {
        id: 'wire-1',
        from: { componentId: 'board-1', portId: '3V3_1' },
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
        to: { componentId: 'board-1', portId: 'GND1' },
        color: '#16a34a',
      },
    ];
    const migrated = migrateLegacyStarterCircuit(existing);
    expect(migrated.components.find((item) => item.id === 'resistor-1')).toMatchObject({
      x: 415,
      y: 366,
    });
    expect(migrated.components.find((item) => item.id === 'button-1')).toMatchObject({
      x: 545,
      y: 320,
    });
    expect(migrated.components.find((item) => item.id === 'led-1')).toMatchObject({
      x: 635,
      y: 300,
    });
    expect(migrated.components.find((item) => item.id === 'board-1')).toMatchObject({
      x: 32,
      y: 112,
    });
    expect(migrated.components.find((item) => item.id === 'led-extra')).toMatchObject({
      x: 900,
      y: 520,
    });
    const migratedBreadboard = migrated.components.find(
      (item) => item.id === 'breadboard-1',
    )!;
    expect(mountedComponentIds(migratedBreadboard)).toEqual([
      'resistor-1',
      'button-1',
      'led-1',
    ]);
    expect(migrated.wires).toHaveLength(5);
    expect(migrated.wires.some((wire) => wire.to.portId === 'GND1')).toBe(false);
    expect(
      migrated.wires.some(
        (wire) => wire.from.componentId === 'breadboard-1' && wire.from.portId === 'T-1',
      ),
    ).toBe(true);
    expect(simulateCircuit(migrated).litLeds['led-1']).toBe(false);
    const pressed = {
      ...migrated,
      components: migrated.components.map((component) =>
        component.id === 'button-1' ? { ...component, pressed: true } : component,
      ),
    };
    expect(simulateCircuit(pressed).litLeds['led-1']).toBe(true);

    const customMoved = {
      ...existing,
      components: existing.components.map((component) =>
        component.id === 'board-1' ? { ...component, x: 48 } : component,
      ),
    };
    expect(migrateLegacyStarterCircuit(customMoved)).toBe(customMoved);
  });

  it('migrates the previous compact floating starter layout into breadboard holes', () => {
    const previous = defaultStarterCircuit();
    const oldPositions: Record<string, { x: number; y: number }> = {
      'board-1': { x: 32, y: 112 },
      'breadboard-1': { x: 336, y: 300 },
      'resistor-1': { x: 344, y: 124 },
      'button-1': { x: 496, y: 100 },
      'led-1': { x: 632, y: 92 },
    };
    const previousBoard = previous.components.find(
      (component) => component.id === 'breadboard-1',
    )!;
    previous.components = previous.components.map((component) => {
      if (component.id === 'breadboard-1') {
        return {
          ...component,
          holes: breadboardHoles(previousBoard).map((hole) => ({
            ...hole,
            occupant: null,
          })),
        };
      }
      return { ...component, ...oldPositions[component.id] };
    });
    previous.wires = [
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
    ];
    const migrated = migrateLegacyStarterCircuit(previous);
    expect(migrated).not.toBe(previous);
    expect(migrated.components.find((item) => item.id === 'resistor-1')).toMatchObject({
      x: 415,
      y: 366,
    });
    const migratedBreadboard = migrated.components.find(
      (item) => item.id === 'breadboard-1',
    )!;
    expect(holeById(migratedBreadboard, 'C4')?.occupant).toEqual({
      componentId: 'resistor-1',
      portId: 'p1',
    });
    expect(
      migrated.wires.some(
        (wire) =>
          wire.from.componentId === 'led-1' &&
          wire.from.portId === 'k' &&
          wire.to.componentId === 'breadboard-1' &&
          wire.to.portId === 'T-15',
      ),
    ).toBe(true);
  });
});

describe('breadboard hole E-R model and move group', () => {
  function breadboardComponent(overrides: Partial<CircuitComponent> = {}): CircuitComponent {
    return {
      id: 'breadboard-1',
      kind: 'breadboard',
      x: 300,
      y: 70,
      rotation: 0,
      label: 'Breadboard',
      properties: {
        breadboardColor: 'white',
        rows: 10,
        columns: 30,
        orientation: 'horizontal',
        showLabels: true,
      },
      ...overrides,
    };
  }

  function mountedComponents(): CircuitComponent[] {
    const breadboard = breadboardComponent();
    const seated = seatComponent(
      [
        breadboard,
        { id: 'led-mounted', kind: 'led', x: 314, y: 42, rotation: 0, label: 'LED' },
        { id: 'resistor-wire-only', kind: 'resistor', x: 900, y: 500, rotation: 0 },
        {
          id: 'board-1',
          kind: 'board',
          x: 32,
          y: 112,
          rotation: 0,
          hardware: 'ESP8266',
        },
      ],
      'led-mounted',
      'breadboard-1',
      [
        { portId: 'a', holeId: 'A1' },
        { portId: 'k', holeId: 'A3' },
      ],
    );
    expect(seated.error).toBeNull();
    return seated.components;
  }

  it('materializes every physical breadboard hole and exposes stable hole queries', () => {
    const breadboard = breadboardComponent();
    const holes = breadboardHoles(breadboard);
    expect(holes).toHaveLength(400);
    expect(holes.map((hole) => hole.id)).toEqual(
      expect.arrayContaining(['A1', 'J30', 'T+1', 'T-25', 'B-1']),
    );
    expect(new Set(holes.map((hole) => hole.id)).size).toBe(400);
    expect(holes[0]).toMatchObject({
      id: 'A1',
      area: 'terminal',
      row: 1,
      column: 1,
      occupant: null,
    });
    expect(holeById(breadboard, 't-15')).toMatchObject({
      id: 'T-15',
      area: 'rail',
      rail: 'T-',
      index: 15,
      occupant: null,
    });
    expect(mountedComponentIds(breadboard)).toEqual([]);
  });

  it('seats pins atomically into hole occupants, derives component mount, and excludes wire-only components from the move group', () => {
    const components = mountedComponents();
    const breadboard = components.find((item) => item.id === 'breadboard-1')!;
    expect(holeById(breadboard, 'A1')?.occupant).toEqual({
      componentId: 'led-mounted',
      portId: 'a',
    });
    expect(holeById(breadboard, 'A3')?.occupant).toEqual({
      componentId: 'led-mounted',
      portId: 'k',
    });
    expect(mountedComponentIds(breadboard)).toEqual(['led-mounted']);
    expect(componentMount(components, 'led-mounted')).toEqual({
      breadboardId: 'breadboard-1',
      componentId: 'led-mounted',
      placements: [
        { portId: 'a', holeId: 'A1' },
        { portId: 'k', holeId: 'A3' },
      ],
    });

    const wireOnly = [
      ...components,
      { id: 'led-wired', kind: 'led' as const, x: 1000, y: 400, rotation: 0 },
    ];
    const wires: CircuitWire[] = [
      {
        id: 'wire-board-res',
        from: { componentId: 'board-1', portId: 'D4' },
        to: { componentId: 'resistor-wire-only', portId: 'p1' },
        color: '#dc2626',
      },
      {
        id: 'wire-res-bb',
        from: { componentId: 'resistor-wire-only', portId: 'p2' },
        to: { componentId: 'breadboard-1', portId: 'B1' },
        color: '#f59e0b',
      },
      {
        id: 'wire-bb-led',
        from: { componentId: 'breadboard-1', portId: 'B1' },
        to: { componentId: 'led-wired', portId: 'a' },
        color: '#0b5cad',
      },
    ];
    expect(wireOnly).toHaveLength(5);
    expect(wires).toHaveLength(3);
    const group = breadboardMoveGroupIds(wireOnly, 'breadboard-1');
    expect(group).toEqual(['breadboard-1', 'led-mounted']);
    expect(group).not.toContain('board-1');
    expect(group).not.toContain('resistor-wire-only');
    expect(group).not.toContain('led-wired');
    expect(breadboardMoveGroupIds(wireOnly, 'resistor-wire-only')).toEqual([]);

    const occupiedFailure = seatComponent(
      components,
      'resistor-wire-only',
      'breadboard-1',
      [{ portId: 'p1', holeId: 'A1' }],
    );
    expect(occupiedFailure.error).toContain('già occupato');
    expect(occupiedFailure.components).toBe(components);

    const badPinFailure = seatComponent(
      components,
      'resistor-wire-only',
      'breadboard-1',
      [{ portId: 'ptrash', holeId: 'B1' }],
    );
    expect(badPinFailure.error).toContain('inesistente');
    expect(badPinFailure.components).toBe(components);

    const duplicatePinFailure = seatComponent(
      components,
      'resistor-wire-only',
      'breadboard-1',
      [
        { portId: 'p1', holeId: 'B1' },
        { portId: 'p1', holeId: 'B2' },
      ],
    );
    expect(duplicatePinFailure.error).toContain('più di una volta');

    const unseated = unseatComponent(components, 'led-mounted');
    expect(mountedComponentIds(unseated.find((item) => item.id === 'breadboard-1')!)).toEqual([]);
    expect(componentMount(unseated, 'led-mounted')).toBeNull();
  });

  it('migrates legacy projects with empty materialized holes and repairs dangling occupants without re-deriving mounts from geometry', () => {
    const legacy = normalizeCircuitState({
      components: [
        breadboardComponent(),
        { id: 'led-geometric', kind: 'led', x: 314, y: 42, rotation: 0 },
      ],
      wires: [],
    });
    const legacyBoard = legacy.components.find((item) => item.id === 'breadboard-1')!;
    expect(breadboardHoles(legacyBoard)).toHaveLength(400);
    expect(breadboardHoles(legacyBoard).every((hole) => hole.occupant === null)).toBe(true);
    expect(breadboardMoveGroupIds(legacy.components, 'breadboard-1')).toEqual([
      'breadboard-1',
    ]);

    const dangling = normalizeCircuitState({
      components: [
        breadboardComponent({
          holes: [
            {
              id: 'A1',
              area: 'terminal',
              row: 1,
              column: 1,
              occupant: { componentId: 'missing-led', portId: 'a' },
            },
            {
              id: 'A3',
              area: 'terminal',
              row: 1,
              column: 3,
              occupant: { componentId: 'led-1', portId: 'k' },
            },
          ],
        }),
        { id: 'led-1', kind: 'led', x: 900, y: 500, rotation: 0 },
      ],
      wires: [],
    });
    const repairedBoard = dangling.components.find((item) => item.id === 'breadboard-1')!;
    expect(holeById(repairedBoard, 'A1')?.occupant).toBeNull();
    expect(holeById(repairedBoard, 'A3')?.occupant).toEqual({
      componentId: 'led-1',
      portId: 'k',
    });
    expect(breadboardMoveGroupIds(dangling.components, 'breadboard-1')).toEqual([
      'breadboard-1',
      'led-1',
    ]);
  });

  it('rebuilds holes on breadboard resize preserving still-valid occupant references', () => {
    const seeded = mountedComponents().find((item) => item.id === 'breadboard-1')!;
    const alsoJ30 = seatComponent(
      [seeded, { id: 'led-edge', kind: 'led', x: 1300, y: 300, rotation: 0 }],
      'led-edge',
      'breadboard-1',
      [{ portId: 'a', holeId: 'J30' }],
    );
    expect(alsoJ30.error).toBeNull();
    const resizedBoard = alsoJ30.components.find((item) => item.id === 'breadboard-1')!;
    const resized = updateWidgetProperties(resizedBoard, { columns: 17 });
    const holes = breadboardHoles(resized);
    expect(holes).toHaveLength(270);
    expect(holeById(resized, 'A1')?.occupant).toEqual({
      componentId: 'led-mounted',
      portId: 'a',
    });
    expect(holeById(resized, 'J30')).toBeNull();
  });
});

describe('auto-seating on breadboard drop', () => {
  it('seats both pins of a dropped component at aligned holes', () => {
    const breadboard: CircuitComponent = {
      id: 'breadboard-1',
      kind: 'breadboard',
      x: 336,
      y: 300,
      rotation: 0,
      label: 'Breadboard',
      properties: {
        breadboardColor: 'white',
        rows: 10,
        columns: 30,
        orientation: 'horizontal',
        showLabels: true,
      },
      holes: breadboardHoles({
        id: 'breadboard-1',
        kind: 'breadboard',
        x: 336,
        y: 300,
        rotation: 0,
        properties: {
          breadboardColor: 'white',
          rows: 10,
          columns: 30,
          orientation: 'horizontal',
          showLabels: true,
        },
      }),
    };
    const resistor: CircuitComponent = {
      id: 'resistor-new',
      kind: 'resistor',
      x: 415 - 5,
      y: 366 + 4,
      rotation: 0,
      properties: { resistanceOhm: 220 },
    };
    const seated = autoSeatComponent([breadboard, resistor], 'resistor-new');
    expect(seated).not.toBeNull();
    const moved = seated!.find((component) => component.id === 'resistor-new')!;
    expect(moved.x).toBe(415);
    expect(moved.y).toBe(366);
    const resultBoard = seated!.find((component) => component.id === 'breadboard-1')!;
    expect(holeById(resultBoard, 'C4')?.occupant).toEqual({
      componentId: 'resistor-new',
      portId: 'p1',
    });
    expect(holeById(resultBoard, 'C11')?.occupant).toEqual({
      componentId: 'resistor-new',
      portId: 'p2',
    });
    expect(autoSeatComponent([breadboard, resistor], 'resistor-new')).not.toBeNull();
    expect(autoSeatComponent([breadboard], 'missing')).toBeNull();
  });
});

describe('resistor colour code', () => {
  it('computes the four colour bands for common resistor values', () => {
    expect(resistorColorBands(220).map((band) => band.name)).toEqual([
      'rosso',
      'rosso',
      'marrone',
      'oro',
    ]);
    expect(resistorColorBands(330).map((band) => band.name)).toEqual([
      'arancione',
      'arancione',
      'marrone',
      'oro',
    ]);
    expect(resistorColorBands(1000).map((band) => band.name)).toEqual([
      'marrone',
      'nero',
      'rosso',
      'oro',
    ]);
    expect(resistorColorBands(4700).map((band) => band.name)).toEqual([
      'giallo',
      'viola',
      'rosso',
      'oro',
    ]);
    expect(resistorColorBands(100).map((band) => band.name)).toEqual([
      'marrone',
      'nero',
      'marrone',
      'oro',
    ]);
    expect(resistorColorBands(220).map((band) => band.role)).toEqual([
      'first',
      'second',
      'multiplier',
      'tolerance',
    ]);
    expect(resistorColorBands(220).map((band) => band.color)).toEqual([
      '#dc2626',
      '#dc2626',
      '#7c4a21',
      '#d4a017',
    ]);
    expect(resistorColorBands(0).map((band) => band.name)).toEqual([
      'rosso',
      'rosso',
      'marrone',
      'oro',
    ]);
  });
});
