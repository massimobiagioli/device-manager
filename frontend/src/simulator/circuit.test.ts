import { describe, expect, it } from 'vitest';
import {
  BOARD_COLOR_OPTIONS,
  BREADBOARD_COLOR_OPTIONS,
  WIDGET_COLOR_OPTIONS,
  componentPorts,
  componentProperties,
  createComponentFromPalette,
  defaultStarterCircuit,
  defaultWidgetProperties,
  normalizeCircuitState,
  paletteItems,
  simulateCircuit,
  updateWidgetProperties,
  validateProjectShape,
} from './circuit';
import type { CircuitState } from './types';

describe('circuit simulator solver', () => {
  it('lights the starter LED through the resistor without warnings', () => {
    const simulation = simulateCircuit(defaultStarterCircuit());
    expect(simulation.powered).toBe(true);
    expect(simulation.shortCircuit).toBe(false);
    expect(simulation.warnings).toEqual([]);
    expect(simulation.litLeds['led-1']).toBe(true);
  });

  it('turns the LED off when the return wire is removed', () => {
    const circuit = defaultStarterCircuit();
    circuit.wires = circuit.wires.filter((wire) => wire.id !== 'wire-3');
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
    }).find((item) => item.portId === 'GND');
    expect(port).toBeDefined();
    expect(port?.x).toBe(220);
    expect(port?.y).toBeCloseTo(85);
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
        language: 'cpp',
        code: 'void setup() {}',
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
