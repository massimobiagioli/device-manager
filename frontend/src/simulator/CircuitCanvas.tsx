import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type PointerEvent,
} from 'react';
import { hardwareLabel } from '../lib/format';
import { WidgetInspector } from './WidgetInspector';
import {
  WORLD_HEIGHT,
  WORLD_WIDTH,
  addWireBendAtMidpoint,
  boardColorOption,
  breadboardColorOption,
  componentDefinition,
  componentDisplayLabel,
  componentPorts,
  componentProperties,
  createComponentFromPalette,
  findWireEndpoint,
  formatVoltage,
  insertWireBend,
  moveWireBend,
  nextWireColor,
  nextWireId,
  paletteItems,
  portPosition,
  removeWireBend,
  rotateComponent,
  simulateCircuit,
  widgetColorOption,
  wireColorLabel,
  wireMidpoint,
  wirePath,
  type PaletteItem,
} from './circuit';
import type {
  CircuitComponent,
  CircuitState,
  CircuitWire,
  WireEndpoint,
} from './types';

interface CircuitCanvasProps {
  circuit: CircuitState;
  hardwareCodes: string[];
  onChange: (next: CircuitState) => void;
}

const COMPONENT_DRAG_TYPE = 'application/x-device-manager-sim-component';

export function CircuitCanvas({ circuit, hardwareCodes, onChange }: CircuitCanvasProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [mode, setMode] = useState<'select' | 'wire'>('select');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedWireId, setSelectedWireId] = useState<string | null>(null);
  const [pendingPort, setPendingPort] = useState<WireEndpoint | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [pointerWorld, setPointerWorld] = useState<{ x: number; y: number } | null>(null);
  const dragRef = useRef<{
    type: 'component' | 'pan' | 'wire-pending' | 'wire-bend';
    id?: string;
    bendId?: string;
    offsetX: number;
    offsetY: number;
    startX: number;
    startY: number;
    panX: number;
    panY: number;
  } | null>(null);

  const palette = useMemo(() => paletteItems(hardwareCodes), [hardwareCodes]);
  const simulation = useMemo(() => simulateCircuit(circuit), [circuit]);
  const selectedComponent = circuit.components.find((item) => item.id === selectedId) || null;
  const selectedWire = circuit.wires.find((item) => item.id === selectedWireId) || null;

  useEffect(() => {
    if (selectedId && !circuit.components.some((item) => item.id === selectedId)) {
      setSelectedId(null);
    }
    if (selectedWireId && !circuit.wires.some((item) => item.id === selectedWireId)) {
      setSelectedWireId(null);
    }
  }, [circuit.components, circuit.wires, selectedId, selectedWireId]);

  useEffect(() => {
    setPendingPort(null);
  }, [mode]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.key === 'Escape') {
        setPendingPort(null);
        setSelectedId(null);
        setSelectedWireId(null);
        dragRef.current = null;
        return;
      }
      if ((event.key === 'Delete' || event.key === 'Backspace') && (selectedId || selectedWireId)) {
        event.preventDefault();
        deleteSelection();
        return;
      }
      if ((event.key === 'r' || event.key === 'R') && selectedId) {
        event.preventDefault();
        rotateSelected();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  function deleteSelection() {
    if (selectedWireId) {
      onChange({ ...circuit, wires: circuit.wires.filter((wire) => wire.id !== selectedWireId) });
      setSelectedWireId(null);
      return;
    }
    if (selectedId) {
      onChange({
        components: circuit.components.filter((component) => component.id !== selectedId),
        wires: circuit.wires.filter(
          (wire) =>
            wire.from.componentId !== selectedId && wire.to.componentId !== selectedId,
        ),
      });
      setSelectedId(null);
      setPendingPort(null);
    }
  }

  function rotateSelected() {
    if (!selectedId) {
      return;
    }
    onChange({
      ...circuit,
      components: circuit.components.map((component) =>
        component.id === selectedId ? rotateComponent(component) : component,
      ),
    });
  }

  function updateWire(nextWire: CircuitWire) {
    onChange({
      ...circuit,
      wires: circuit.wires.map((wire) => (wire.id === nextWire.id ? nextWire : wire)),
    });
  }

  function handleAddWireBend() {
    if (!selectedWire) {
      return;
    }
    const endpoints = findWireEndpoint(circuit.components, selectedWire);
    if (!endpoints.start || !endpoints.end) {
      return;
    }
    const result = addWireBendAtMidpoint(selectedWire, endpoints.start, endpoints.end);
    updateWire(result.wire);
  }

  function handleRemoveWireBend(bendId: string) {
    if (!selectedWire) {
      return;
    }
    updateWire(removeWireBend(selectedWire, bendId));
  }

  function handleStraightenWire() {
    if (!selectedWire) {
      return;
    }
    updateWire({ ...selectedWire, bends: [] });
  }

  function handleWirePointerDown(
    event: PointerEvent<SVGPathElement>,
    wire: CircuitWire,
  ) {
    if (mode !== 'select' || event.button !== 0) {
      return;
    }
    event.stopPropagation();
    setSelectedWireId(wire.id);
    setSelectedId(null);
    setPendingPort(null);
    dragRef.current = {
      type: 'wire-pending',
      id: wire.id,
      offsetX: 0,
      offsetY: 0,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  }

  function handleWireBendPointerDown(
    event: PointerEvent<SVGGElement>,
    wire: CircuitWire,
    bendId: string,
    bendX: number,
    bendY: number,
  ) {
    if (mode !== 'select' || event.button !== 0) {
      return;
    }
    event.stopPropagation();
    setSelectedWireId(wire.id);
    setSelectedId(null);
    const world = clientToWorld(event.clientX, event.clientY);
    dragRef.current = {
      type: 'wire-bend',
      id: wire.id,
      bendId,
      offsetX: world.x - bendX,
      offsetY: world.y - bendY,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  }

  function handleWireHandleKeyDown(
    event: ReactKeyboardEvent<SVGGElement>,
    wire: CircuitWire,
    bendId: string,
    bendX: number,
    bendY: number,
  ) {
    if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      event.stopPropagation();
      updateWire(removeWireBend(wire, bendId));
      return;
    }
    const step = event.shiftKey ? 2 : 10;
    let dx = 0;
    let dy = 0;
    if (event.key === 'ArrowLeft') {
      dx = -step;
    } else if (event.key === 'ArrowRight') {
      dx = step;
    } else if (event.key === 'ArrowUp') {
      dy = -step;
    } else if (event.key === 'ArrowDown') {
      dy = step;
    }
    if (dx !== 0 || dy !== 0) {
      event.preventDefault();
      event.stopPropagation();
      updateWire(moveWireBend(wire, bendId, bendX + dx, bendY + dy));
    }
  }

  function addFromPalette(item: PaletteItem) {
    const existingBoards = circuit.components.length;
    const fallbackX = 180 + (existingBoards % 4) * 150;
    const fallbackY = 480 + Math.floor(existingBoards / 4) * 70;
    const component = createComponentFromPalette(item, fallbackX, fallbackY);
    onChange({ ...circuit, components: [...circuit.components, component] });
    setSelectedId(component.id);
    setSelectedWireId(null);
    setMode('select');
  }

  function clientToWorld(clientX: number, clientY: number): { x: number; y: number } {
    const svg = svgRef.current;
    if (!svg) {
      return { x: 0, y: 0 };
    }
    const rect = svg.getBoundingClientRect();
    const width = rect.width || 1;
    const height = rect.height || 1;
    const viewX = ((clientX - rect.left) / width) * WORLD_WIDTH;
    const viewY = ((clientY - rect.top) / height) * WORLD_HEIGHT;
    return { x: (viewX - pan.x) / zoom, y: (viewY - pan.y) / zoom };
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const key = event.dataTransfer.getData(COMPONENT_DRAG_TYPE);
    const item = palette.find((entry) => entry.key === key);
    if (!item) {
      return;
    }
    const point = clientToWorld(event.clientX, event.clientY);
    const component = createComponentFromPalette(item, point.x, point.y);
    onChange({ ...circuit, components: [...circuit.components, component] });
    setSelectedId(component.id);
    setSelectedWireId(null);
    setMode('select');
  }

  function handleBackgroundPointerDown(event: PointerEvent<SVGSVGElement>) {
    if (event.button !== 0) {
      return;
    }
    setSelectedId(null);
    setSelectedWireId(null);
    setPendingPort(null);
    dragRef.current = {
      type: 'pan',
      offsetX: 0,
      offsetY: 0,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  }

  function handleComponentPointerDown(
    event: PointerEvent<SVGGElement>,
    component: CircuitComponent,
  ) {
    if (mode === 'wire') {
      return;
    }
    if (event.button !== 0) {
      return;
    }
    event.stopPropagation();
    setSelectedId(component.id);
    setSelectedWireId(null);
    const world = clientToWorld(event.clientX, event.clientY);
    dragRef.current = {
      type: 'component',
      id: component.id,
      offsetX: world.x - component.x,
      offsetY: world.y - component.y,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  }

  function handlePointerMove(event: PointerEvent<SVGSVGElement>) {
    const world = clientToWorld(event.clientX, event.clientY);
    setPointerWorld(world);
    const drag = dragRef.current;
    if (!drag) {
      return;
    }
    if (drag.type === 'pan') {
      const svg = svgRef.current;
      const rect = svg?.getBoundingClientRect();
      const width = rect?.width || 1;
      const height = rect?.height || 1;
      const dx = ((event.clientX - drag.startX) / width) * WORLD_WIDTH;
      const dy = ((event.clientY - drag.startY) / height) * WORLD_HEIGHT;
      setPan({ x: drag.panX + dx, y: drag.panY + dy });
      return;
    }
    if (drag.type === 'wire-pending' && drag.id) {
      if (Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) < 4) {
        return;
      }
      const wire = circuit.wires.find((item) => item.id === drag.id);
      const endpoints = wire ? findWireEndpoint(circuit.components, wire) : null;
      if (!wire || !endpoints?.start || !endpoints?.end) {
        dragRef.current = null;
        return;
      }
      const x = Math.round(world.x / 5) * 5;
      const y = Math.round(world.y / 5) * 5;
      const result = insertWireBend(wire, endpoints.start, endpoints.end, x, y);
      updateWire(result.wire);
      dragRef.current = {
        ...drag,
        type: 'wire-bend',
        bendId: result.bend.id,
        offsetX: 0,
        offsetY: 0,
      };
      return;
    }
    if (drag.type === 'wire-bend' && drag.id && drag.bendId) {
      const wire = circuit.wires.find((item) => item.id === drag.id);
      if (!wire) {
        return;
      }
      const x = Math.round((world.x - drag.offsetX) / 5) * 5;
      const y = Math.round((world.y - drag.offsetY) / 5) * 5;
      updateWire(moveWireBend(wire, drag.bendId, x, y));
      return;
    }
    if (drag.type === 'component' && drag.id) {
      const x = Math.round((world.x - drag.offsetX) / 10) * 10;
      const y = Math.round((world.y - drag.offsetY) / 10) * 10;
      onChange({
        ...circuit,
        components: circuit.components.map((component) =>
          component.id === drag.id ? { ...component, x, y } : component,
        ),
      });
    }
  }

  function handlePointerUp() {
    dragRef.current = null;
  }

  function handlePortClick(component: CircuitComponent, portId: string) {
    if (mode !== 'wire') {
      return;
    }
    const endpoint: WireEndpoint = { componentId: component.id, portId };
    if (!pendingPort) {
      setPendingPort(endpoint);
      return;
    }
    if (
      pendingPort.componentId === endpoint.componentId &&
      pendingPort.portId === endpoint.portId
    ) {
      setPendingPort(null);
      return;
    }
    const wire: CircuitWire = {
      id: nextWireId(),
      from: pendingPort,
      to: endpoint,
      color: nextWireColor(circuit.wires.length),
    };
    onChange({ ...circuit, wires: [...circuit.wires, wire] });
    setPendingPort(null);
    setSelectedWireId(wire.id);
    setSelectedId(null);
    setMode('select');
  }

  function adjustZoom(delta: number, clientX?: number, clientY?: number) {
    const nextZoom = Math.min(2, Math.max(0.5, Number((zoom + delta).toFixed(2))));
    if (nextZoom === zoom) {
      return;
    }
    const svg = svgRef.current;
    if (svg && clientX !== undefined && clientY !== undefined) {
      const rect = svg.getBoundingClientRect();
      const width = rect.width || 1;
      const height = rect.height || 1;
      const viewX = ((clientX - rect.left) / width) * WORLD_WIDTH;
      const viewY = ((clientY - rect.top) / height) * WORLD_HEIGHT;
      const worldX = (viewX - pan.x) / zoom;
      const worldY = (viewY - pan.y) / zoom;
      setPan({ x: viewX - worldX * nextZoom, y: viewY - worldY * nextZoom });
    } else {
      const centerX = WORLD_WIDTH / 2;
      const centerY = WORLD_HEIGHT / 2;
      const worldX = (centerX - pan.x) / zoom;
      const worldY = (centerY - pan.y) / zoom;
      setPan({ x: centerX - worldX * nextZoom, y: centerY - worldY * nextZoom });
    }
    setZoom(nextZoom);
  }

  function toggleButton(component: CircuitComponent, event: MouseEvent) {
    if (mode !== 'select') {
      return;
    }
    event.stopPropagation();
    setSelectedId(component.id);
    setSelectedWireId(null);
    onChange({
      ...circuit,
      components: circuit.components.map((item) =>
        item.id === component.id ? { ...item, pressed: !item.pressed } : item,
      ),
    });
  }

  function renderComponent(component: CircuitComponent) {
    const definition = componentDefinition(component.kind);
    const selected = component.id === selectedId;
    const ports = componentPorts(component);
    const lit = Boolean(simulation.litLeds[component.id]);
    const label = componentDisplayLabel(component);
    const properties = componentProperties(component);
    const ledColors = widgetColorOption(properties.color);
    const buttonColors = widgetColorOption(properties.color);
    const breadboardColors = breadboardColorOption(properties.breadboardColor);
    const boardColors = boardColorOption(properties.boardColor);
    const voltage = properties.voltage || 3.3;
    return (
      <g
        key={component.id}
        transform={`translate(${component.x} ${component.y}) rotate(${component.rotation} ${definition.width / 2} ${definition.height / 2})`}
        className={`sim-component sim-component-${component.kind}${selected ? ' is-selected' : ''}${component.pressed ? ' is-pressed' : ''}`}
        onPointerDown={(event) => handleComponentPointerDown(event, component)}
        onClick={(event) => {
          if (mode !== 'select') {
            return;
          }
          if (component.kind === 'pushbutton') {
            toggleButton(component, event);
          } else {
            event.stopPropagation();
            setSelectedId(component.id);
            setSelectedWireId(null);
          }
        }}
        tabIndex={0}
        role="button"
        aria-label={`${label}${component.kind === 'pushbutton' ? `${properties.contactType === 'NC' ? ', normalmente chiuso' : ', normalmente aperto'}, ${component.pressed ? 'premuto' : 'non premuto'}` : ''}`}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            event.stopPropagation();
            if (component.kind === 'pushbutton') {
              setSelectedId(component.id);
              setSelectedWireId(null);
              onChange({
                ...circuit,
                components: circuit.components.map((item) =>
                  item.id === component.id ? { ...item, pressed: !item.pressed } : item,
                ),
              });
            } else {
              setSelectedId(component.id);
              setSelectedWireId(null);
            }
          }
        }}
        data-component-id={component.id}
        data-component-kind={component.kind}
      >
        {component.kind === 'breadboard' && (
          <>
            <rect
              x={0}
              y={0}
              width={definition.width}
              height={definition.height}
              rx={12}
              fill={breadboardColors.fill}
              stroke={breadboardColors.stroke}
              strokeWidth={2}
            />
            <line
              x1={22}
              y1={70}
              x2={definition.width - 22}
              y2={70}
              stroke={breadboardColors.divider}
              strokeWidth={2}
              strokeDasharray="6 6"
            />
            <text x={12} y={26} className="sim-part-label" fill={breadboardColors.text}>
              {label}
            </text>
            <text x={14} y={40} className="sim-mini-label" fill={breadboardColors.text}>
              A
            </text>
            <text x={14} y={88} className="sim-mini-label" fill={breadboardColors.text}>
              B
            </text>
            {ports.map((port) => (
              <g key={port.portId}>
                <circle
                  cx={port.x - component.x}
                  cy={port.y - component.y}
                  r={5}
                  fill={properties.breadboardColor === 'white' ? '#3b4a59' : '#cbd5e1'}
                />
                <circle
                  cx={port.x - component.x}
                  cy={port.y - component.y}
                  r={2}
                  fill={properties.breadboardColor === 'white' ? '#f8fafc' : '#0f172a'}
                />
              </g>
            ))}
          </>
        )}
        {component.kind === 'board' && (
          <>
            <rect
              x={0}
              y={0}
              width={definition.width}
              height={definition.height}
              rx={14}
              fill={boardColors.fill}
              stroke={boardColors.stroke}
              strokeWidth={2}
            />
            <rect x={74} y={8} width={72} height={26} rx={5} fill="#cbd5e1" stroke="#64748b" />
            <rect x={98} y={18} width={24} height={7} rx={2} fill="#334155" />
            <rect
              x={72}
              y={48}
              width={76}
              height={58}
              rx={8}
              fill="#0f172a"
              stroke="#94a3b8"
            />
            <text x={110} y={68} textAnchor="middle" className="sim-chip-label">
              {component.hardware || label}
            </text>
            <text x={110} y={84} textAnchor="middle" className="sim-chip-sub">
              virtual board
            </text>
            <circle cx={175} cy={125} r={6} fill={simulation.powered ? '#22c55e' : '#64748b'} />
            <text x={110} y={132} textAnchor="middle" className="sim-part-label-light">
              {label}
            </text>
            <text x={16} y={26} className="sim-pin-label">
              3V3
            </text>
            <text x={16} y={78} className="sim-pin-label">
              GND
            </text>
          </>
        )}
        {component.kind === 'led' && (
          <>
            <line
              x1={20}
              y1={86}
              x2={20}
              y2={42}
              stroke="#64748b"
              strokeWidth={3}
              strokeLinecap="round"
            />
            <line
              x1={50}
              y1={86}
              x2={50}
              y2={42}
              stroke="#64748b"
              strokeWidth={3}
              strokeLinecap="round"
            />
            {lit && (
              <circle
                cx={35}
                cy={34}
                r={34}
                fill={ledColors.glow}
                opacity={0.22}
                className="sim-led-glow"
              />
            )}
            <circle
              cx={35}
              cy={34}
              r={22}
              fill={lit ? ledColors.on : ledColors.off}
              stroke={lit ? ledColors.stroke : '#64748b'}
              strokeWidth={2}
            />
            <circle cx={28} cy={27} r={6} fill="#ffffff" opacity={lit ? 0.65 : 0.45} />
            <text x={35} y={72} textAnchor="middle" className="sim-part-label">
              {label}
            </text>
          </>
        )}
        {component.kind === 'resistor' && (
          <>
            <line x1={0} y1={20} x2={22} y2={20} stroke="#64748b" strokeWidth={3} />
            <line x1={88} y1={20} x2={110} y2={20} stroke="#64748b" strokeWidth={3} />
            <path
              d="M 22 20 L 30 7 L 42 33 L 54 7 L 66 33 L 78 7 L 88 20"
              fill="none"
              stroke="#b45309"
              strokeWidth={3}
              strokeLinejoin="round"
            />
            <text x={55} y={36} textAnchor="middle" className="sim-part-label">
              {label}
            </text>
          </>
        )}
        {component.kind === 'pushbutton' && (
          <>
            <rect
              x={8}
              y={12}
              width={64}
              height={46}
              rx={8}
              fill="#334155"
              stroke="#1e293b"
              strokeWidth={2}
            />
            <circle
              cx={40}
              cy={34}
              r={18}
              fill={component.pressed ? buttonColors.buttonOn : buttonColors.buttonOff}
              stroke={component.pressed ? '#f59e0b' : '#1e293b'}
              strokeWidth={component.pressed ? 3 : 2}
            />
            <circle
              cx={40}
              cy={34}
              r={9}
              fill={component.pressed ? buttonColors.buttonRing : '#e2e8f0'}
            />
            {properties.contactType === 'NC' && (
              <text x={40} y={22} textAnchor="middle" className="sim-nc-badge">
                NC
              </text>
            )}
            <line x1={20} y1={58} x2={20} y2={66} stroke="#64748b" strokeWidth={3} />
            <line x1={60} y1={58} x2={60} y2={66} stroke="#64748b" strokeWidth={3} />
            <text x={40} y={74} textAnchor="middle" className="sim-part-label">
              {label}
            </text>
          </>
        )}
        {component.kind === 'power' && (
          <>
            <rect
              x={10}
              y={10}
              width={70}
              height={48}
              rx={8}
              fill="#fef3c7"
              stroke="#b45309"
              strokeWidth={2}
            />
            <text x={45} y={32} textAnchor="middle" className="sim-power-label">
              {formatVoltage(voltage)}
            </text>
            <text x={45} y={48} textAnchor="middle" className="sim-power-label">
              {label === formatVoltage(voltage) ? 'DC' : label}
            </text>
            <line x1={25} y1={58} x2={25} y2={74} stroke="#64748b" strokeWidth={3} />
            <line x1={65} y1={58} x2={65} y2={74} stroke="#64748b" strokeWidth={3} />
            <text x={25} y={72} textAnchor="middle" className="sim-mini-label">
              -
            </text>
            <text x={65} y={72} textAnchor="middle" className="sim-mini-label">
              +
            </text>
          </>
        )}
        {selected && (
          <rect
            x={-8}
            y={-8}
            width={definition.width + 16}
            height={definition.height + 16}
            rx={12}
            fill="none"
            stroke="#f59e0b"
            strokeWidth={2}
            strokeDasharray="6 4"
            pointerEvents="none"
          />
        )}
      </g>
    );
  }

  const pendingPosition = pendingPort ? portPosition(circuit.components, pendingPort) : null;

  return (
    <div className="sim-workspace">
      <aside className="sim-palette" aria-label="Palette componenti">
        <div className="sim-palette-header">
          <h3>Componenti</h3>
          <span className="muted">Trascina sulla breadboard o clicca per aggiungere</span>
        </div>
        <div className="sim-palette-list">
          {palette.map((item) => (
            <button
              key={item.key}
              type="button"
              className="sim-palette-item"
              draggable
              onDragStart={(event) => {
                event.dataTransfer.setData(COMPONENT_DRAG_TYPE, item.key);
                event.dataTransfer.setData('text/plain', item.label);
                event.dataTransfer.effectAllowed = 'copy';
              }}
              onClick={() => addFromPalette(item)}
              aria-label={`Aggiungi ${item.label}`}
              title={item.description}
            >
              <span className={`sim-palette-glyph sim-glyph-${item.kind}`} aria-hidden="true" />
              <span className="sim-palette-text">
                <span>{item.label}</span>
                <span className="sim-palette-hint">{item.propertyHint}</span>
              </span>
            </button>
          ))}
        </div>
        <p className="sim-palette-tip muted">
          {hardwareCodes.length > 0
            ? `Board disponibili dal catalogo: ${hardwareCodes.map(hardwareLabel).join(', ')}`
            : `Board base: ${['ESP8266', 'RPI_PICO', 'ESP32_C3'].map(hardwareLabel).join(', ')}`}
        </p>
      </aside>

      <div className="sim-canvas-column">
        <div className="sim-toolbar" role="toolbar" aria-label="Strumenti circuito">
          <div className="button-row">
            <button
              type="button"
              className={mode === 'select' ? 'primary' : 'secondary'}
              aria-pressed={mode === 'select'}
              onClick={() => setMode('select')}
            >
              Seleziona
            </button>
            <button
              type="button"
              className={mode === 'wire' ? 'primary' : 'secondary'}
              aria-pressed={mode === 'wire'}
              onClick={() => setMode('wire')}
            >
              Collega fili
            </button>
          </div>
          <div className="button-row">
            <button
              type="button"
              className="secondary"
              onClick={rotateSelected}
              disabled={!selectedComponent}
            >
              Ruota
            </button>
            <button
              type="button"
              className="secondary"
              onClick={deleteSelection}
              disabled={!selectedComponent && !selectedWire}
            >
              Elimina
            </button>
          </div>
          <div className="sim-zoom-controls" aria-label="Zoom circuito">
            <button
              type="button"
              className="secondary sim-icon-button"
              onClick={() => adjustZoom(-0.1)}
              aria-label="Riduci zoom"
              title="Riduci zoom"
            >
              −
            </button>
            <span className="sim-zoom-value" role="status" aria-label="Livello zoom">
              {Math.round(zoom * 100)}%
            </span>
            <button
              type="button"
              className="secondary sim-icon-button"
              onClick={() => adjustZoom(0.1)}
              aria-label="Aumenta zoom"
              title="Aumenta zoom"
            >
              +
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
              }}
              aria-label="Reimposta zoom"
            >
              Reset
            </button>
          </div>
        </div>

        <div
          className={`sim-canvas-surface${mode === 'wire' ? ' is-wiring' : ''}`}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = 'copy';
          }}
          onDrop={handleDrop}
        >
          <svg
            ref={svgRef}
            className="sim-svg"
            viewBox={`0 0 ${WORLD_WIDTH} ${WORLD_HEIGHT}`}
            role="img"
            aria-label="Editor circuito: breadboard, board, componenti e fili"
            onPointerDown={handleBackgroundPointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerLeave={() => {
              setPointerWorld(null);
              dragRef.current = null;
            }}
            onWheel={(event) => {
              event.preventDefault();
              adjustZoom(event.deltaY < 0 ? 0.1 : -0.1, event.clientX, event.clientY);
            }}
          >
            <defs>
              <pattern id="circuit-grid" width="20" height="20" patternUnits="userSpaceOnUse">
                <path
                  d="M 20 0 L 0 0 0 20"
                  fill="none"
                  stroke="#dbe4ed"
                  strokeWidth="1"
                />
              </pattern>
            </defs>
            <rect x={0} y={0} width={WORLD_WIDTH} height={WORLD_HEIGHT} fill="#f8fafc" />
            <g transform={`translate(${pan.x} ${pan.y}) scale(${zoom})`}>
              <rect
                x={0}
                y={0}
                width={WORLD_WIDTH}
                height={WORLD_HEIGHT}
                fill="url(#circuit-grid)"
              />
              {circuit.wires.map((wire) => {
                const endpoints = findWireEndpoint(circuit.components, wire);
                if (!endpoints.start || !endpoints.end) {
                  return null;
                }
                const bends = wire.bends || [];
                const path = wirePath(endpoints.start, endpoints.end, bends);
                const selected = wire.id === selectedWireId;
                const midpoint = selected
                  ? wireMidpoint(endpoints.start, endpoints.end, bends)
                  : null;
                return (
                  <g key={wire.id} className="sim-wire" data-wire-id={wire.id}>
                    <path
                      d={path}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={16}
                      className="sim-wire-hit"
                      onPointerDown={(event) => handleWirePointerDown(event, wire)}
                      onClick={(event) => {
                        event.stopPropagation();
                        if (mode === 'select') {
                          setSelectedWireId(wire.id);
                          setSelectedId(null);
                        }
                      }}
                    />
                    <path
                      d={path}
                      fill="none"
                      stroke={wire.color}
                      strokeWidth={selected ? 5 : 3}
                      strokeLinecap="round"
                      opacity={selected ? 1 : 0.9}
                      pointerEvents="none"
                    />
                    {selected && (
                      <path
                        d={path}
                        fill="none"
                        stroke="#f59e0b"
                        strokeWidth={9}
                        strokeLinecap="round"
                        opacity={0.35}
                        pointerEvents="none"
                      />
                    )}
                    <circle
                      cx={endpoints.start.x}
                      cy={endpoints.start.y}
                      r={3.5}
                      fill={wire.color}
                      pointerEvents="none"
                    />
                    <circle
                      cx={endpoints.end.x}
                      cy={endpoints.end.y}
                      r={3.5}
                      fill={wire.color}
                      pointerEvents="none"
                    />
                    {selected && mode === 'select' && bends.length === 0 && midpoint && (
                      <g
                        className="sim-wire-add-handle"
                        transform={`translate(${midpoint.x} ${midpoint.y})`}
                        role="button"
                        tabIndex={0}
                        aria-label="Aggiungi piega al filo"
                        onPointerDown={(event) => event.stopPropagation()}
                        onClick={(event) => {
                          event.stopPropagation();
                          handleAddWireBend();
                        }}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter' || event.key === ' ') {
                            event.preventDefault();
                            event.stopPropagation();
                            handleAddWireBend();
                          }
                        }}
                      >
                        <circle r={15} fill="transparent" />
                        <circle r={10} className="sim-wire-handle-ring" />
                        <path d="M -4 0 L 4 0 M 0 -4 L 0 4" className="sim-wire-handle-plus" />
                        <title>Trascina il filo o clicca per aggiungere una piega</title>
                      </g>
                    )}
                    {selected &&
                      mode === 'select' &&
                      bends.map((bend, index) => (
                        <g
                          key={bend.id}
                          className="sim-wire-handle sim-wire-bend-handle"
                          transform={`translate(${bend.x} ${bend.y})`}
                          role="button"
                          tabIndex={0}
                          aria-label={`Piega ${index + 1} del filo ${wireColorLabel(wire.color)}. Frecce per spostare, Canc per rimuovere.`}
                          data-bend-id={bend.id}
                          data-wire-id={wire.id}
                          onPointerDown={(event) =>
                            handleWireBendPointerDown(
                              event,
                              wire,
                              bend.id,
                              bend.x,
                              bend.y,
                            )
                          }
                          onDoubleClick={(event) => {
                            event.stopPropagation();
                            updateWire(removeWireBend(wire, bend.id));
                          }}
                          onKeyDown={(event) =>
                            handleWireHandleKeyDown(
                              event,
                              wire,
                              bend.id,
                              bend.x,
                              bend.y,
                            )
                          }
                        >
                          <circle r={16} fill="transparent" />
                          <circle r={9} className="sim-wire-handle-ring" />
                          <circle r={3} className="sim-wire-handle-dot" />
                        </g>
                      ))}
                  </g>
                );
              })}
              {pendingPosition && pointerWorld && (
                <path
                  d={wirePath(pendingPosition, pointerWorld)}
                  fill="none"
                  stroke="#0b5cad"
                  strokeWidth={3}
                  strokeDasharray="8 6"
                  pointerEvents="none"
                />
              )}
              {circuit.components.map(renderComponent)}
              {circuit.components.flatMap((component) =>
                componentPorts(component).map((port) => {
                  const isPending =
                    pendingPort?.componentId === port.componentId &&
                    pendingPort?.portId === port.portId;
                  return (
                    <g
                      key={`${port.componentId}:${port.portId}`}
                      className={`sim-port${mode === 'wire' ? ' is-wire-target' : ''}${isPending ? ' is-pending' : ''}`}
                      onPointerDown={(event) => event.stopPropagation()}
                      onClick={(event) => {
                        event.stopPropagation();
                        handlePortClick(component, port.portId);
                      }}
                      data-port-component={port.componentId}
                      data-port-id={port.portId}
                    >
                      <circle
                        cx={port.x}
                        cy={port.y}
                        r={mode === 'wire' ? 10 : 6}
                        fill={isPending ? '#f59e0b' : mode === 'wire' ? '#dbeafe' : '#ffffff'}
                        stroke={mode === 'wire' ? '#0b5cad' : '#64748b'}
                        strokeWidth={mode === 'wire' ? 2 : 1.5}
                        opacity={mode === 'wire' ? 0.95 : 0.65}
                      />
                      <title>{`${port.label} · ${component.label || component.kind}`}</title>
                    </g>
                  );
                }),
              )}
            </g>
          </svg>
          <div className="sim-canvas-legend" aria-live="polite">
            <span className={`badge ${simulation.powered ? 'badge-online' : 'badge-neutral'}`}>
              {simulation.powered
                ? `LED acceso${Object.values(simulation.litLeds).filter(Boolean).length > 1 ? 'i' : ''}`
                : 'Circuito non alimentato'}
            </span>
            {simulation.warnings.map((warning) => (
              <span key={warning} className="sim-warning">
                {warning}
              </span>
            ))}
          </div>
        </div>
        <p className="muted sim-canvas-hint">
          {mode === 'wire'
            ? pendingPort
              ? 'Seleziona il secondo foro/pin per completare il filo. Esc annulla.'
              : 'Seleziona il primo foro/pin da collegare.'
            : 'Trascina i componenti per spostarli, clicca un pulsante per premerlo. Per piegare un filo trascinalo: compare una maniglia da spostare. Seleziona un widget o un filo per modificarne le proprietà. Rotella per zoom.'}
        </p>
      </div>
      <WidgetInspector
        component={selectedComponent}
        wire={selectedWire}
        components={circuit.components}
        onUpdate={(next) => {
          onChange({
            ...circuit,
            components: circuit.components.map((component) =>
              component.id === next.id ? next : component,
            ),
          });
        }}
        onUpdateWire={updateWire}
        onAddWireBend={handleAddWireBend}
        onRemoveWireBend={handleRemoveWireBend}
        onStraightenWire={handleStraightenWire}
        onRotate={rotateSelected}
        onDelete={deleteSelection}
      />
    </div>
  );
}
