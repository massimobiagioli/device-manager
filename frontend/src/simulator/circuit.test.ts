import { describe, expect, it } from 'vitest';
import {
  BOARD_COLOR_OPTIONS,
  BREADBOARD_COLOR_OPTIONS,
  WIDGET_COLOR_OPTIONS,
  WIRE_COLOR_OPTIONS,
  ESP8266_PINS,
  addWireBendAtMidpoint,
  breadboardBaseGeometry,
  breadboardMoveGroupIds,
  breadboardPinCount,
  breadboardPinGroups,
  breadboardGeometry,
  componentDefinition,
  componentPorts,
  componentProperties,
  createComponentFromPalette,
  defaultStarterCircuit,
  defaultWidgetProperties,
  insertWireBend,
  moveWireBend,
  normalizeCircuitState,
  paletteItems,
  removeWireBend,
  replaceWireEndpoint,
  resistorColorBands,
  resolvePortId,
  simulateCircuit,
  snapWirePoint,
  updateWidgetProperties,
  validateProjectShape,
  wireColorLabel,
  wireMidpoint,
  wirePath,
  wireSegmentMidpoints,
} from './circuit';
import type { CircuitState, CircuitWire } from './types';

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


describe('breadboard move group', () => {
  it('collects components wired to the breadboard, directly or transitively, but not boards', () => {
    const circuit = defaultStarterCircuit();
    circuit.wires = [
      {
        id: 'w-resistor-board',
        from: { componentId: 'board-1', portId: '3V3' },
        to: { componentId: 'resistor-1', portId: 'p1' },
        color: '#dc2626',
      },
      {
        id: 'w-resistor-bb',
        from: { componentId: 'resistor-1', portId: 'p2' },
        to: { componentId: 'breadboard-1', portId: 'A1' },
        color: '#f59e0b',
      },
      {
        id: 'w-bb-led',
        from: { componentId: 'breadboard-1', portId: 'B1' },
        to: { componentId: 'led-1', portId: 'a' },
        color: '#0b5cad',
      },
      {
        id: 'w-led-button',
        from: { componentId: 'led-1', portId: 'k' },
        to: { componentId: 'button-1', portId: 'p1' },
        color: '#16a34a',
      },
    ];
    const group = breadboardMoveGroupIds(
      circuit.components,
      circuit.wires,
      'breadboard-1',
    );
    expect(group).toEqual(
      expect.arrayContaining(['breadboard-1', 'resistor-1', 'led-1', 'button-1']),
    );
    expect(group).not.toContain('board-1');
    expect(breadboardMoveGroupIds(circuit.components, circuit.wires, 'resistor-1')).toEqual([
      'resistor-1',
    ]);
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
