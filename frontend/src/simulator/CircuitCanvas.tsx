import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type PointerEvent,
  type ReactNode,
} from 'react';
import { hardwareLabel } from '../lib/format';
import { WidgetInspector } from './WidgetInspector';
import {
  ESP8266_HEIGHT,
  ESP8266_PINS,
  ESP8266_WIDTH,
  WORLD_HEIGHT,
  WORLD_WIDTH,
  addWireBendAtMidpoint,
  boardColorOption,
  autoSeatComponent,
  breadboardMoveGroupIds,
  breadboardBaseGeometry,
  breadboardColorOption,
  clampBreadboardColumns,
  clampBreadboardRows,
  componentDefinition,
  componentDisplayLabel,
  componentMount,
  componentPorts,
  componentProperties,
  createComponentFromPalette,
  findPortNear,
  findWireEndpoint,
  formatVoltage,
  insertWireBend,
  moveWireBend,
  nextWireColor,
  nextWireId,
  paletteItems,
  portPosition,
  removeWireBend,
  replaceWireEndpoint,
  resistorColorBands,
  rotateComponent,
  snapWirePoint,
  wireCanAddBend,
  wireSegmentMidpoints,
  simulateCircuit,
  unseatComponent,
  widgetColorOption,
  wireColorLabel,
  wirePath,
  type PaletteItem,
} from './circuit';
import type {
  CircuitComponent,
  CircuitState,
  CircuitWire,
  WireBend,
  WireEndpoint,
} from './types';

interface CircuitCanvasProps {
  circuit: CircuitState;
  hardwareCodes: string[];
  onChange: (next: CircuitState) => void;
  sessionState?: 'idle' | 'running' | 'paused';
  canInteract?: boolean;
  onPauseToggle?: () => void;
  onSessionReset?: () => void;
  belowCanvas?: ReactNode;
}

const COMPONENT_DRAG_TYPE = 'application/x-device-manager-sim-component';

export function CircuitCanvas({
  circuit,
  hardwareCodes,
  onChange,
  sessionState = 'idle',
  canInteract = true,
  onPauseToggle,
  onSessionReset,
  belowCanvas,
}: CircuitCanvasProps) {
  const locked = sessionState !== 'idle';
  const svgRef = useRef<SVGSVGElement>(null);
  const ignoreNextPortClickRef = useRef(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedWireId, setSelectedWireId] = useState<string | null>(null);
  const [pendingPort, setPendingPort] = useState<WireEndpoint | null>(null);
  const [hoverPort, setHoverPort] = useState<WireEndpoint | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [pointerWorld, setPointerWorld] = useState<{ x: number; y: number } | null>(null);
  const [snapTarget, setSnapTarget] = useState<{
    x: number;
    y: number;
    label: string;
    endpoint?: WireEndpoint;
  } | null>(null);
  const dragRef = useRef<{
    type:
      | 'component'
      | 'pan'
      | 'wire-new'
      | 'wire-pending'
      | 'wire-bend'
      | 'wire-endpoint'
      | 'wire-add';
    id?: string;
    bendId?: string;
    endpointSide?: 'from' | 'to';
    originalEndpoint?: WireEndpoint;
    fromEndpoint?: WireEndpoint;
    snappedEndpoint?: WireEndpoint | null;
    moved?: boolean;
    offsetX: number;
    offsetY: number;
    startX: number;
    startY: number;
    panX: number;
    panY: number;
    memberIds?: string[];
    initialPositions?: Record<string, { x: number; y: number }>;
    initialBends?: Record<string, WireBend[]>;
    lastComponents?: CircuitComponent[];
    lastDeltaX?: number;
    lastDeltaY?: number;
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
    if (locked) {
      setPendingPort(null);
      setHoverPort(null);
      setSnapTarget(null);
      dragRef.current = null;
    }
  }, [locked]);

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
        setHoverPort(null);
        setSnapTarget(null);
        setSelectedId(null);
        setSelectedWireId(null);
        dragRef.current = null;
        return;
      }
      if (
        !locked &&
        (event.key === 'Delete' || event.key === 'Backspace') &&
        (selectedId || selectedWireId)
      ) {
        event.preventDefault();
        deleteSelection();
        return;
      }
      if (!locked && (event.key === 'r' || event.key === 'R') && selectedId) {
        event.preventDefault();
        rotateSelected();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  function emitChange(next: CircuitState) {
    onChange(next);
  }

  function deleteSelection() {
    if (locked) {
      return;
    }
    if (selectedWireId) {
      emitChange({
        ...circuit,
        wires: circuit.wires.filter((wire) => wire.id !== selectedWireId),
      });
      setSelectedWireId(null);
      return;
    }
    if (selectedId) {
      const remaining = unseatComponent(
        circuit.components.filter((component) => component.id !== selectedId),
        selectedId,
      );
      emitChange({
        components: remaining,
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
    if (locked || !selectedId) {
      return;
    }
    const rotated = circuit.components.map((component) =>
      component.id === selectedId ? rotateComponent(component) : component,
    );
    const wasSeated = Boolean(componentMount(circuit.components, selectedId));
    emitChange({
      ...circuit,
      components: wasSeated
        ? unseatComponent(rotated, selectedId)
        : rotated,
    });
  }

  function updateWire(nextWire: CircuitWire) {
    if (locked) {
      return;
    }
    emitChange({
      ...circuit,
      wires: circuit.wires.map((wire) => (wire.id === nextWire.id ? nextWire : wire)),
    });
  }



  function handleAddWireBend() {
    if (locked || !selectedWire || !wireCanAddBend(selectedWire)) {
      return;
    }
    const endpoints = findWireEndpoint(circuit.components, selectedWire);
    if (!endpoints.start || !endpoints.end) {
      return;
    }
    const result = addWireBendAtMidpoint(selectedWire, endpoints.start, endpoints.end);
    updateWire(result.wire);
  }

  function handleAddWireSegmentBend(
    event: PointerEvent<SVGGElement>,
    wire: CircuitWire,
    _segment: number,
    midpoint: { x: number; y: number },
  ) {
    if (locked || event.button !== 0 || !wireCanAddBend(wire)) {
      return;
    }
    event.stopPropagation();
    event.preventDefault();
    const endpoints = findWireEndpoint(circuit.components, wire);
    if (!endpoints.start || !endpoints.end) {
      return;
    }
    const result = insertWireBend(
      wire,
      endpoints.start,
      endpoints.end,
      midpoint.x,
      midpoint.y,
    );
    updateWire(result.wire);
    setSelectedWireId(wire.id);
    setSelectedId(null);
    dragRef.current = {
      type: 'wire-add',
      id: wire.id,
      bendId: result.bend.id,
      offsetX: 0,
      offsetY: 0,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  }

  function handleWireEndpointPointerDown(
    event: PointerEvent<SVGGElement>,
    wire: CircuitWire,
    side: 'from' | 'to',
  ) {
    if (event.button !== 0) {
      return;
    }
    event.stopPropagation();
    setSelectedWireId(wire.id);
    setSelectedId(null);
    if (locked) {
      return;
    }
    dragRef.current = {
      type: 'wire-endpoint',
      id: wire.id,
      endpointSide: side,
      originalEndpoint: { ...wire[side] },
      snappedEndpoint: null,
      offsetX: 0,
      offsetY: 0,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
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
    if (event.button !== 0) {
      return;
    }
    event.stopPropagation();
    setSelectedWireId(wire.id);
    setSelectedId(null);
    setPendingPort(null);
    if (locked) {
      return;
    }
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
    if (locked || event.button !== 0) {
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
    if (locked) {
      return;
    }
    if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      event.stopPropagation();
      updateWire(removeWireBend(wire, bendId));
      return;
    }
    const step = event.shiftKey ? 1 : 8;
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
    if (locked) {
      return;
    }
    const existingBoards = circuit.components.length;
    const fallbackX = 180 + (existingBoards % 4) * 150;
    const fallbackY = 480 + Math.floor(existingBoards / 4) * 70;
    const component = createComponentFromPalette(item, fallbackX, fallbackY);
    const candidate = [...circuit.components, component];
    const nextComponents = autoSeatComponent(candidate, component.id) ?? candidate;
    emitChange({ ...circuit, components: nextComponents });
    setSelectedId(component.id);
    setSelectedWireId(null);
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
    if (locked) {
      return;
    }
    const key = event.dataTransfer.getData(COMPONENT_DRAG_TYPE);
    const item = palette.find((entry) => entry.key === key);
    if (!item) {
      return;
    }
    const point = clientToWorld(event.clientX, event.clientY);
    const component = createComponentFromPalette(item, point.x, point.y);
    const candidate = [...circuit.components, component];
    const nextComponents = autoSeatComponent(candidate, component.id) ?? candidate;
    emitChange({ ...circuit, components: nextComponents });
    setSelectedId(component.id);
    setSelectedWireId(null);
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

  function startWireGesture(
    event: PointerEvent<SVGElement>,
    endpoint: WireEndpoint,
  ) {
    if (locked || event.button !== 0) {
      return;
    }
    event.stopPropagation();
    ignoreNextPortClickRef.current = false;
    dragRef.current = {
      type: 'wire-new',
      fromEndpoint: endpoint,
      snappedEndpoint: null,
      moved: false,
      offsetX: 0,
      offsetY: 0,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  }

  function handlePortPointerDown(
    event: PointerEvent<SVGGElement>,
    component: CircuitComponent,
    portId: string,
  ) {
    event.stopPropagation();
    startWireGesture(event, { componentId: component.id, portId });
  }

  function handleComponentPointerDown(
    event: PointerEvent<SVGGElement>,
    component: CircuitComponent,
  ) {
    if (event.button !== 0) {
      return;
    }
    event.stopPropagation();
    if (locked) {
      setSelectedId(component.id);
      setSelectedWireId(null);
      return;
    }
    const world = clientToWorld(event.clientX, event.clientY);
    if (component.kind !== 'breadboard') {
      const near = findPortNear(circuit.components, world.x, world.y, 16);
      if (near && near.componentId === component.id) {
        startWireGesture(event, { componentId: near.componentId, portId: near.portId });
        return;
      }
    }
    setSelectedId(component.id);
    setSelectedWireId(null);
    const memberIds =
      component.kind === 'breadboard'
        ? breadboardMoveGroupIds(circuit.components, component.id)
        : [component.id];
    const memberSet = new Set(memberIds);
    const initialPositions: Record<string, { x: number; y: number }> = {};
    for (const member of circuit.components) {
      if (memberSet.has(member.id)) {
        initialPositions[member.id] = { x: member.x, y: member.y };
      }
    }
    const initialBends: Record<string, WireBend[]> = {};
    for (const wire of circuit.wires) {
      if (
        memberSet.has(wire.from.componentId) &&
        memberSet.has(wire.to.componentId) &&
        wire.bends?.length
      ) {
        initialBends[wire.id] = wire.bends.map((bend) => ({ ...bend }));
      }
    }
    dragRef.current = {
      type: 'component',
      id: component.id,
      offsetX: world.x - component.x,
      offsetY: world.y - component.y,
      startX: event.clientX,
      startY: event.clientY,
      panX: pan.x,
      panY: pan.y,
      memberIds,
      initialPositions,
      initialBends,
    };
  }

  function handlePointerMove(event: PointerEvent<SVGSVGElement>) {
    const world = clientToWorld(event.clientX, event.clientY);
    setPointerWorld(world);
    const drag = dragRef.current;
    if (!drag) {
      if (locked) {
        setHoverPort(null);
        setSnapTarget(null);
        return;
      }
      const near = findPortNear(circuit.components, world.x, world.y, pendingPort ? 28 : 22);
      if (pendingPort && near && !sameEndpoint(near, pendingPort)) {
        const endpoint = { componentId: near.componentId, portId: near.portId };
        setHoverPort(endpoint);
        setSnapTarget({
          x: near.x,
          y: near.y,
          label: near.title || near.label,
          endpoint,
        });
        setPointerWorld({ x: near.x, y: near.y });
      } else if (!pendingPort && near) {
        setHoverPort({ componentId: near.componentId, portId: near.portId });
        setSnapTarget(null);
      } else {
        setHoverPort(null);
        setSnapTarget(null);
      }
      return;
    }
    if (drag.type === 'wire-new' && drag.fromEndpoint) {
      const moved =
        Boolean(drag.moved) ||
        Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) >= 4;
      if (!moved) {
        return;
      }
      drag.moved = true;
      setPendingPort(drag.fromEndpoint);
      setSelectedId(null);
      setSelectedWireId(null);
      const near = findPortNear(circuit.components, world.x, world.y, 28);
      if (near && !sameEndpoint(near, drag.fromEndpoint)) {
        const endpoint = { componentId: near.componentId, portId: near.portId };
        drag.snappedEndpoint = endpoint;
        setHoverPort(endpoint);
        setSnapTarget({
          x: near.x,
          y: near.y,
          label: near.title || near.label,
          endpoint,
        });
        setPointerWorld({ x: near.x, y: near.y });
      } else {
        drag.snappedEndpoint = null;
        setHoverPort(null);
        setSnapTarget(null);
      }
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
      const x = snapWirePoint(world.x);
      const y = snapWirePoint(world.y);
      if (!wireCanAddBend(wire)) {
        dragRef.current = null;
        return;
      }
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
      const x = snapWirePoint(world.x - drag.offsetX);
      const y = snapWirePoint(world.y - drag.offsetY);
      updateWire(moveWireBend(wire, drag.bendId, x, y));
      return;
    }
    if (drag.type === 'wire-add' && drag.id) {
      const wire = circuit.wires.find((item) => item.id === drag.id);
      if (!wire) {
        return;
      }
      const x = snapWirePoint(world.x);
      const y = snapWirePoint(world.y);
      if (drag.bendId) {
        updateWire(moveWireBend(wire, drag.bendId, x, y));
      }
      return;
    }
    if (drag.type === 'wire-endpoint' && drag.id && drag.endpointSide) {
      const wire = circuit.wires.find((item) => item.id === drag.id);
      if (!wire) {
        return;
      }
      const near = findPortNear(circuit.components, world.x, world.y, 26);
      if (near) {
        const target = { componentId: near.componentId, portId: near.portId };
        drag.snappedEndpoint = target;
        setHoverPort(target);
        setSnapTarget({
          x: near.x,
          y: near.y,
          label: near.title || near.label,
          endpoint: target,
        });
        if (
          JSON.stringify(wire[drag.endpointSide]) !== JSON.stringify(target)
        ) {
          updateWire(replaceWireEndpoint(wire, drag.endpointSide, target));
        }
      } else {
        drag.snappedEndpoint = null;
        setHoverPort(null);
        setSnapTarget(null);
      }
      return;
    }
    if (drag.type === 'component' && drag.id) {
      setHoverPort(null);
      setSnapTarget(null);
      const initial = drag.initialPositions?.[drag.id];
      if (!initial || !drag.initialPositions) {
        return;
      }
      const deltaX = Math.round((world.x - drag.offsetX - initial.x) / 10) * 10;
      const deltaY = Math.round((world.y - drag.offsetY - initial.y) / 10) * 10;
      const memberSet = new Set(drag.memberIds || [drag.id]);
      const draggingBreadboard =
        circuit.components.find((component) => component.id === drag.id)?.kind ===
        'breadboard';
      if (drag.lastDeltaX === deltaX && drag.lastDeltaY === deltaY) {
        return;
      }
      drag.lastDeltaX = deltaX;
      drag.lastDeltaY = deltaY;
      if (deltaX === 0 && deltaY === 0) {
        return;
      }
      const movedComponents = circuit.components.map((component) => {
        const origin = drag.initialPositions?.[component.id];
        return origin
          ? { ...component, x: origin.x + deltaX, y: origin.y + deltaY }
          : component;
      });
      let nextComponents = movedComponents;
      if (!draggingBreadboard) {
        // Moving a non-breadboard component detaches its pin references until
        // drop, where autoSeatComponent may seat it on valid free holes.
        nextComponents = unseatComponent(movedComponents, drag.id);
      }
      drag.lastComponents = nextComponents;
      emitChange({
        ...circuit,
        components: nextComponents,
        wires: circuit.wires.map((wire) => {
          if (
            !(
              memberSet.has(wire.from.componentId) &&
              memberSet.has(wire.to.componentId)
            )
          ) {
            return wire;
          }
          const originBends = drag.initialBends?.[wire.id];
          if (!originBends || !wire.bends) {
            return wire;
          }
          return {
            ...wire,
            bends: originBends.map((bend) => ({
              ...bend,
              x: bend.x + deltaX,
              y: bend.y + deltaY,
            })),
          };
        }),
      });
    }
  }

  function sameEndpoint(
    a: WireEndpoint,
    b: WireEndpoint,
  ): boolean {
    return a.componentId === b.componentId && a.portId === b.portId;
  }

  function connectWire(from: WireEndpoint, to: WireEndpoint) {
    const wire: CircuitWire = {
      id: nextWireId(),
      from,
      to,
      color: nextWireColor(circuit.wires.length),
    };
    emitChange({ ...circuit, wires: [...circuit.wires, wire] });
    setPendingPort(null);
    setHoverPort(null);
    setSnapTarget(null);
    setPointerWorld(null);
    setSelectedWireId(wire.id);
    setSelectedId(null);
  }

  function handlePointerUp(event?: PointerEvent<SVGSVGElement>) {
    const drag = dragRef.current;
    if (drag?.type === 'wire-new' && drag.fromEndpoint) {
      if (drag.moved) {
        ignoreNextPortClickRef.current = true;
        window.setTimeout(() => {
          ignoreNextPortClickRef.current = false;
        }, 0);
        let target = drag.snappedEndpoint;
        if (!target && event) {
          const world = clientToWorld(event.clientX, event.clientY);
          const near = findPortNear(circuit.components, world.x, world.y, 28);
          if (near && !sameEndpoint(near, drag.fromEndpoint)) {
            target = { componentId: near.componentId, portId: near.portId };
          }
        }
        if (target && !sameEndpoint(drag.fromEndpoint, target)) {
          connectWire(drag.fromEndpoint, target);
        } else {
          setPendingPort(null);
          setHoverPort(null);
          setSnapTarget(null);
          setPointerWorld(null);
        }
      }
      dragRef.current = null;
      setSnapTarget(null);
      return;
    }
    if (drag?.type === 'wire-endpoint' && drag.id && drag.endpointSide) {
      const wire = circuit.wires.find((item) => item.id === drag.id);
      if (wire) {
        if (drag.snappedEndpoint) {
          updateWire(replaceWireEndpoint(wire, drag.endpointSide, drag.snappedEndpoint));
          setSelectedWireId(wire.id);
        } else if (drag.originalEndpoint) {
          updateWire(replaceWireEndpoint(wire, drag.endpointSide, drag.originalEndpoint));
        }
      }
      setHoverPort(null);
      setSnapTarget(null);
    }
    if (drag?.type === 'wire-add') {
      setSelectedWireId(drag.id || null);
    }
    if (drag?.type === 'component' && drag.id && drag.lastComponents) {
      const dragged = drag.lastComponents.find((component) => component.id === drag.id);
      if (dragged && dragged.kind !== 'breadboard') {
        const seated = autoSeatComponent(drag.lastComponents, drag.id);
        if (seated) {
          emitChange({ ...circuit, components: seated });
        }
      }
    }
    dragRef.current = null;
  }

  function handlePortClick(component: CircuitComponent, portId: string) {
    if (locked) {
      return;
    }
    if (ignoreNextPortClickRef.current) {
      ignoreNextPortClickRef.current = false;
      return;
    }
    const endpoint: WireEndpoint = { componentId: component.id, portId };
    setSelectedId(null);
    setSelectedWireId(null);
    if (!pendingPort) {
      setPendingPort(endpoint);
      return;
    }
    if (sameEndpoint(pendingPort, endpoint)) {
      setPendingPort(null);
      return;
    }
    connectWire(pendingPort, endpoint);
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
    if (sessionState !== 'running' || !canInteract) {
      return;
    }
    event.stopPropagation();
    setSelectedId(component.id);
    setSelectedWireId(null);
    emitChange({
      ...circuit,
      components: circuit.components.map((item) =>
        item.id === component.id ? { ...item, pressed: !item.pressed } : item,
      ),
    });
  }

  function renderComponent(component: CircuitComponent) {
    const definition = componentDefinition(
      component.kind,
      component.properties,
      component.hardware,
    );
    const selected = component.id === selectedId;
    const lit = Boolean(simulation.litLeds[component.id]);
    const label = componentDisplayLabel(component);
    const properties = componentProperties(component);
    const ledColors = widgetColorOption(properties.color);
    const buttonColors = widgetColorOption(properties.color);
    const breadboardColors = breadboardColorOption(properties.breadboardColor);
    const boardColors = boardColorOption(properties.boardColor);
    const voltage = properties.voltage || 3.3;
    const resistorOhms =
      component.kind === 'resistor' &&
      typeof properties.resistanceOhm === 'number' &&
      properties.resistanceOhm > 0
        ? properties.resistanceOhm
        : 220;
    const resistorBands =
      component.kind === 'resistor' ? resistorColorBands(resistorOhms) : [];
    const isSeated =
      component.kind !== 'breadboard' &&
      component.kind !== 'board' &&
      Boolean(componentMount(circuit.components, component.id));
    return (
      <g
        key={component.id}
        transform={`translate(${component.x} ${component.y}) rotate(${component.rotation} ${definition.width / 2} ${definition.height / 2})`}
        className={`sim-component sim-component-${component.kind}${selected ? ' is-selected' : ''}${component.pressed ? ' is-pressed' : ''}${isSeated ? ' is-seated' : ''}`}
        onPointerDown={(event) => handleComponentPointerDown(event, component)}
        onClick={(event) => {
          if (ignoreNextPortClickRef.current) {
            ignoreNextPortClickRef.current = false;
            return;
          }
          if (component.kind === 'pushbutton' && sessionState === 'running' && canInteract) {
            toggleButton(component, event);
          } else {
            event.stopPropagation();
            setSelectedId(component.id);
            setSelectedWireId(null);
          }
        }}
        tabIndex={0}
        role="button"
        aria-label={
          component.kind === 'breadboard'
            ? `Breadboard ${clampBreadboardColumns(properties.columns ?? 30)} colonne per ${clampBreadboardRows(properties.rows ?? 10)} righe, ${(properties.rows ?? 10) * (properties.columns ?? 30) + 100} punti`
            : `${label}${component.kind === 'pushbutton' ? `${properties.contactType === 'NC' ? ', normalmente chiuso' : ', normalmente aperto'}, ${component.pressed ? 'premuto' : 'non premuto'}` : ''}${component.kind === 'resistor' ? `, bande colore ${resistorBands.map((band) => band.name).join(' ')}` : ''}`
        }
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            event.stopPropagation();
            if (component.kind === 'pushbutton' && sessionState === 'running' && canInteract) {
              setSelectedId(component.id);
              setSelectedWireId(null);
              emitChange({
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
        data-seated={isSeated ? 'true' : undefined}
      >
        {component.kind === 'breadboard' && (() => {
          const rows = clampBreadboardRows(properties.rows ?? 10);
          const columns = clampBreadboardColumns(properties.columns ?? 30);
          const base = breadboardBaseGeometry(rows, columns);
          const topRows = Math.ceil(rows / 2);
          const topStart = 58;
          const pitch = 14;
          const bottomStart = topStart + topRows * pitch + 10;
          const ravineY = topStart + (topRows - 1) * pitch + 4;
          const showLabels = properties.showLabels !== false;
          const vertical = (properties.orientation || 'horizontal') === 'vertical';
          const totalPoints = rows * columns + 100;
          const columnStep = columns <= 30 ? 1 : 5;
          return (
            <g
              transform={
                vertical ? `translate(${definition.width} 0) rotate(90)` : undefined
              }
            >
              <rect
                x={0}
                y={0}
                width={base.width}
                height={base.height}
                rx={12}
                fill={breadboardColors.fill}
                stroke={breadboardColors.stroke}
                strokeWidth={2}
              />
              <rect
                x={6}
                y={7}
                width={base.width - 12}
                height={29}
                rx={5}
                fill={properties.breadboardColor === 'white' ? '#fee2e2' : '#7f1d1d'}
                opacity={0.45}
              />
              <rect
                x={6}
                y={base.height - 43}
                width={base.width - 12}
                height={29}
                rx={5}
                fill={properties.breadboardColor === 'white' ? '#dbeafe' : '#1e3a8a'}
                opacity={0.45}
              />
              <line
                x1={12}
                y1={ravineY}
                x2={base.width - 12}
                y2={ravineY}
                stroke={breadboardColors.divider}
                strokeWidth={2}
                strokeDasharray="6 6"
              />
              {showLabels && (
                <>
                  <text x={10} y={20} className="sim-mini-label" fill={breadboardColors.text}>
                    +
                  </text>
                  <text x={10} y={33} className="sim-mini-label" fill={breadboardColors.text}>
                    −
                  </text>
                  <text
                    x={10}
                    y={base.height - 31}
                    className="sim-mini-label"
                    fill={breadboardColors.text}
                  >
                    +
                  </text>
                  <text
                    x={10}
                    y={base.height - 18}
                    className="sim-mini-label"
                    fill={breadboardColors.text}
                  >
                    −
                  </text>
                  {Array.from({ length: rows }, (_, index) => {
                    const letter = 'ABCDEFGHIJ'[index];
                    const y =
                      index < topRows
                        ? topStart + index * pitch
                        : bottomStart + (index - topRows) * pitch;
                    return (
                      <text
                        key={letter}
                        x={18}
                        y={y + 3}
                        textAnchor="middle"
                        className="sim-breadboard-label"
                        fill={breadboardColors.text}
                      >
                        {letter}
                      </text>
                    );
                  })}
                  {Array.from({ length: columns }, (_, index) => {
                    const column = index + 1;
                    if (
                      column !== 1 &&
                      column !== columns &&
                      column % columnStep !== 0 &&
                      columns > 30
                    ) {
                      return null;
                    }
                    if (columns > 30 && column !== 1 && column !== columns && column % 5 !== 0) {
                      return null;
                    }
                    const x = base.ports[`A${column}`]?.x ?? 34;
                    return (
                      <text
                        key={`col-${column}`}
                        x={x}
                        y={49}
                        textAnchor="middle"
                        className="sim-breadboard-label"
                        fill={breadboardColors.text}
                      >
                        {column}
                      </text>
                    );
                  })}
                </>
              )}
              <text
                x={14}
                y={base.height - 8}
                className="sim-breadboard-caption"
                fill={breadboardColors.text}
              >
                {label}
              </text>
              <text
                x={base.width - 14}
                y={base.height - 8}
                textAnchor="end"
                className="sim-breadboard-caption"
                fill={breadboardColors.text}
              >
                {columns} × {rows} · {totalPoints} punti
              </text>
            </g>
          );
        })()}
        {component.kind === 'board' && (component.hardware || '').toUpperCase() === 'ESP8266' && (
          <>
            <rect
              x={0}
              y={0}
              width={ESP8266_WIDTH}
              height={ESP8266_HEIGHT}
              rx={16}
              fill={boardColors.fill}
              stroke={boardColors.stroke}
              strokeWidth={2}
            />
            <rect x={10} y={8} width={44} height={42} rx={4} fill="#0b2239" stroke="#7dd3fc" strokeDasharray="4 3" />
            <path d="M 18 40 V 22 H 28 V 34 H 38 V 14 H 46" fill="none" stroke="#fbbf24" strokeWidth={1.5} />
            <rect x={58} y={112} width={120} height={128} rx={8} fill="#0f172a" stroke="#94a3b8" />
            <text x={118} y={168} textAnchor="middle" className="sim-chip-label">
              ESP8266EX
            </text>
            <text x={118} y={186} textAnchor="middle" className="sim-chip-sub">
              Wi-Fi SoC
            </text>
            <rect x={70} y={264} width={96} height={58} rx={6} fill="#1f2937" stroke="#cbd5e1" />
            <text x={118} y={288} textAnchor="middle" className="sim-chip-sub">
              NodeMCU · LoLin
            </text>
            <text x={118} y={304} textAnchor="middle" className="sim-chip-sub">
              {label}
            </text>
            <rect x={92} y={ESP8266_HEIGHT - 28} width={52} height={20} rx={5} fill="#cbd5e1" stroke="#64748b" />
            <text x={118} y={ESP8266_HEIGHT - 14} textAnchor="middle" className="sim-usb-label">
              Micro-USB
            </text>
            {ESP8266_PINS.map((pin) => (
              <text
                key={`label-${pin.key}`}
                x={pin.side === 'left' ? 29 : ESP8266_WIDTH - 29}
                y={32 + (pin.row - 1) * 21 + 2.4}
                textAnchor={pin.side === 'left' ? 'start' : 'end'}
                className={`sim-board-pin-label sim-pin-role-${pin.role}`}
              >
                {pin.label}
              </text>
            ))}
          </>
        )}
        {component.kind === 'board' && (component.hardware || '').toUpperCase() !== 'ESP8266' && (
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
            <line x1={0} y1={20} x2={25} y2={20} stroke="#94a3b8" strokeWidth={5} />
            <line x1={85} y1={20} x2={105} y2={20} stroke="#94a3b8" strokeWidth={5} />
            <line x1={0} y1={20} x2={25} y2={20} stroke="#e2e8f0" strokeWidth={2} />
            <line x1={85} y1={20} x2={105} y2={20} stroke="#e2e8f0" strokeWidth={2} />
            <rect
              x={24}
              y={6}
              width={62}
              height={28}
              rx={10}
              fill="#d8b56f"
              stroke="#7c4a21"
              strokeWidth={1.5}
            />
            <rect
              x={27}
              y={8}
              width={56}
              height={8}
              rx={4}
              fill="#f5e2b8"
              opacity={0.7}
            />
            <rect
              x={28}
              y={28}
              width={54}
              height={4}
              rx={2}
              fill="#a97a3c"
              opacity={0.45}
            />
            {resistorBands.map((band, index) => {
              const xPositions = [37, 47, 57, 73];
              return (
                <rect
                  key={`${band.role}-${index}`}
                  x={xPositions[index]}
                  y={7}
                  width={index === 3 ? 7 : 5.5}
                  height={26}
                  rx={1.2}
                  fill={band.color}
                  stroke={band.name === 'bianco' ? '#94a3b8' : 'rgba(15, 23, 42, 0.28)'}
                  strokeWidth={0.7}
                  data-resistor-band={band.role}
                  data-band-name={band.name}
                  data-band-color={band.color}
                />
              );
            })}
            <text x={55} y={38} textAnchor="middle" className="sim-part-label">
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
            <line x1={65} y1={58} x2={65} y2={66} stroke="#64748b" strokeWidth={3} />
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
            <line x1={70} y1={58} x2={70} y2={74} stroke="#64748b" strokeWidth={3} />
            <text x={25} y={72} textAnchor="middle" className="sim-mini-label">
              -
            </text>
            <text x={70} y={72} textAnchor="middle" className="sim-mini-label">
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
    <div className={`sim-workspace${sessionState === 'running' ? ' is-simulating' : ''}${sessionState === 'paused' ? ' is-paused' : ''}`}>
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
              title={locked ? 'Modifiche bloccate durante la simulazione' : item.description}
              disabled={locked}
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
              className="secondary"
              onClick={rotateSelected}
              disabled={locked || !selectedComponent}
            >
              Ruota
            </button>
            <button
              type="button"
              className="secondary"
              onClick={deleteSelection}
              disabled={locked || (!selectedComponent && !selectedWire)}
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
          className={`sim-canvas-surface${sessionState === 'running' ? ' is-running' : ''}${sessionState === 'paused' ? ' is-paused' : ''}`}
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = 'copy';
          }}
          onDrop={handleDrop}
        >
          {sessionState !== 'idle' && (
            <div
              className={`sim-canvas-chip sim-canvas-chip-${sessionState}`}
              role="group"
              aria-label="Controlli sessione simulazione"
            >
              <span className="sim-canvas-chip-label">
                {sessionState === 'running' ? 'In esecuzione' : 'In pausa'}
              </span>
              <button
                type="button"
                className="secondary sim-chip-button"
                onClick={onPauseToggle}
                aria-pressed={sessionState === 'paused'}
              >
                {sessionState === 'paused' ? 'Riprendi' : 'Pausa'}
              </button>
              <button
                type="button"
                className="secondary sim-chip-button"
                onClick={onSessionReset}
              >
                Ripristina
              </button>
            </div>
          )}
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
              setHoverPort(null);
              setSnapTarget(null);
              dragRef.current = null;
              setPendingPort(null);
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
              {circuit.wires.map((wire) => {
                const endpoints = findWireEndpoint(circuit.components, wire);
                if (!endpoints.start || !endpoints.end) {
                  return null;
                }
                const bends = wire.bends || [];
                const path = wirePath(endpoints.start, endpoints.end, bends);
                const selected = wire.id === selectedWireId;
                const segmentMidpoints = selected
                  ? wireSegmentMidpoints(endpoints.start, endpoints.end, bends)
                  : [];
                return (
                  <g
                    key={wire.id}
                    className={`sim-wire${selected ? ' is-selected' : ''}`}
                    data-wire-id={wire.id}
                  >
                    <path
                      d={path}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={16}
                      className="sim-wire-hit"
                      onPointerDown={(event) => handleWirePointerDown(event, wire)}
                      onDoubleClick={(event) => {
                        event.stopPropagation();
                        if (wireCanAddBend(wire)) {
                          handleAddWireBend();
                        }
                      }}
                      onClick={(event) => {
                        event.stopPropagation();
                        setSelectedWireId(wire.id);
                        setSelectedId(null);
                        setPendingPort(null);
                      }}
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
                    <path
                      d={path}
                      fill="none"
                      stroke={wire.color}
                      strokeWidth={selected ? 4.2 : 2.8}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      opacity={selected ? 1 : 0.92}
                      pointerEvents="none"
                    />
                    <circle
                      cx={endpoints.start.x}
                      cy={endpoints.start.y}
                      r={4}
                      fill={wire.color}
                      stroke="#ffffff"
                      strokeWidth={1.2}
                      pointerEvents="none"
                    />
                    <circle
                      cx={endpoints.end.x}
                      cy={endpoints.end.y}
                      r={4}
                      fill={wire.color}
                      stroke="#ffffff"
                      strokeWidth={1.2}
                      pointerEvents="none"
                    />
                    {selected && (
                      <>
                        <g
                          className="sim-wire-handle sim-wire-endpoint-handle"
                          transform={`translate(${endpoints.start.x} ${endpoints.start.y})`}
                          role="button"
                          tabIndex={0}
                          aria-label="Estremo A: trascina su un pin per ricollegare"
                          data-wire-endpoint="from"
                          onPointerDown={(event) =>
                            handleWireEndpointPointerDown(event, wire, 'from')
                          }
                        >
                          <circle r={18} fill="transparent" />
                          <circle r={10} className="sim-wire-endpoint-ring" />
                          <circle r={3.5} className="sim-wire-endpoint-dot" />
                        </g>
                        <g
                          className="sim-wire-handle sim-wire-endpoint-handle"
                          transform={`translate(${endpoints.end.x} ${endpoints.end.y})`}
                          role="button"
                          tabIndex={0}
                          aria-label="Estremo B: trascina su un pin per ricollegare"
                          data-wire-endpoint="to"
                          onPointerDown={(event) =>
                            handleWireEndpointPointerDown(event, wire, 'to')
                          }
                        >
                          <circle r={18} fill="transparent" />
                          <circle r={10} className="sim-wire-endpoint-ring" />
                          <circle r={3.5} className="sim-wire-endpoint-dot" />
                        </g>
                      </>
                    )}
                    {selected &&
                      wireCanAddBend(wire) &&
                      segmentMidpoints.map(({ segment, point }) => (
                        <g
                          key={`add-${segment}`}
                          className="sim-wire-add-handle"
                          transform={`translate(${point.x} ${point.y})`}
                          role="button"
                          tabIndex={0}
                          aria-label={`Aggiungi piega al segmento ${segment + 1}`}
                          data-wire-segment={segment}
                          onPointerDown={(event) =>
                            handleAddWireSegmentBend(event, wire, segment, point)
                          }
                          onKeyDown={(event) => {
                            if (event.key === 'Enter' || event.key === ' ') {
                              event.preventDefault();
                              event.stopPropagation();
                              handleAddWireBend();
                            }
                          }}
                        >
                          <circle r={16} fill="transparent" />
                          <circle r={9} className="sim-wire-handle-ring" />
                          <path
                            d="M -4 0 L 4 0 M 0 -4 L 0 4"
                            className="sim-wire-handle-plus"
                          />
                          <title>Trascina per creare una piega</title>
                        </g>
                      ))}
                    {selected &&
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
                          <circle r={18} fill="transparent" />
                          <circle r={9} className="sim-wire-handle-ring" />
                          <circle r={3} className="sim-wire-handle-dot" />
                        </g>
                      ))}
                  </g>
                );
              })}
              {circuit.components.flatMap((component) =>
                componentPorts(component).map((port) => {
                  const endpoint = { componentId: port.componentId, portId: port.portId };
                  const isPending =
                    pendingPort?.componentId === port.componentId &&
                    pendingPort?.portId === port.portId;
                  const isHovered =
                    hoverPort?.componentId === port.componentId &&
                    hoverPort?.portId === port.portId;
                  const isSnap =
                    snapTarget?.endpoint?.componentId === port.componentId &&
                    snapTarget?.endpoint?.portId === port.portId;
                  const isBreadboard = component.kind === 'breadboard';
                  const isBoard = component.kind === 'board';
                  const isRail =
                    isBreadboard &&
                    (port.portId.startsWith('T+') ||
                      port.portId.startsWith('T-') ||
                      port.portId.startsWith('B+') ||
                      port.portId.startsWith('B-'));
                  const hitRadius = isBreadboard ? 6.5 : isBoard ? 10 : 16;
                  const focusRadius = isBreadboard ? 7 : isBoard ? 12 : 14;
                  return (
                    <g
                      key={`${port.componentId}:${port.portId}`}
                      className={`sim-port${isPending ? ' is-pending' : ''}${isHovered ? ' is-hovered' : ''}${isSnap ? ' is-snap' : ''}`}
                      onPointerDown={(event) =>
                        handlePortPointerDown(event, component, port.portId)
                      }
                      onClick={(event) => {
                        event.stopPropagation();
                        handlePortClick(component, port.portId);
                      }}
                      data-port-component={port.componentId}
                      data-port-id={port.portId}
                      data-port-endpoint={`${endpoint.componentId}:${endpoint.portId}`}
                    >
                      {(isPending || isHovered || isSnap) && (
                        <circle
                          cx={port.x}
                          cy={port.y}
                          r={focusRadius}
                          className="sim-port-focus-ring"
                          pointerEvents="none"
                        />
                      )}
                      {isBreadboard && (
                        <>
                          <circle
                            cx={port.x}
                            cy={port.y}
                            r={3.4}
                            fill={
                              component.properties?.breadboardColor === 'white'
                                ? isRail
                                  ? '#64748b'
                                  : '#3b4a59'
                                : '#cbd5e1'
                            }
                          />
                          <circle
                            cx={port.x}
                            cy={port.y}
                            r={1.2}
                            fill={
                              component.properties?.breadboardColor === 'white'
                                ? '#f8fafc'
                                : '#0f172a'
                            }
                          />
                        </>
                      )}
                      {isBoard && (
                        <>
                          <circle
                            cx={port.x}
                            cy={port.y}
                            r={(component.hardware || '').toUpperCase() === 'ESP8266' ? 5.6 : 4}
                            fill="#d4a017"
                            stroke="#7c5a00"
                            strokeWidth={1.1}
                          />
                          <circle
                            cx={port.x}
                            cy={port.y}
                            r={(component.hardware || '').toUpperCase() === 'ESP8266' ? 2.1 : 1.6}
                            fill="#3b2a00"
                          />
                        </>
                      )}
                      {!isBreadboard && !isBoard && (
                        <circle
                          cx={port.x}
                          cy={port.y}
                          r={3.5}
                          fill="#64748b"
                          opacity={0.8}
                        />
                      )}
                      <circle
                        cx={port.x}
                        cy={port.y}
                        r={hitRadius}
                        fill="transparent"
                        className="sim-port-hit"
                      />
                      <title>{`${port.title || port.label} · ${component.label || component.kind}`}</title>
                    </g>
                  );
                }),
              )}
              {snapTarget && (
                <g
                  className="sim-wire-snap-ring"
                  transform={`translate(${snapTarget.x} ${snapTarget.y})`}
                  pointerEvents="none"
                >
                  <circle r={13} className="sim-wire-snap-ring-outer" />
                  <circle r={5} className="sim-wire-snap-ring-inner" />
                  <text y={-18} textAnchor="middle" className="sim-wire-snap-label">
                    {snapTarget.label}
                  </text>
                </g>
              )}
            </g>
          </svg>
          <div className="sim-canvas-legend" aria-live="polite">
            <span className={`badge ${simulation.powered ? 'badge-online' : 'badge-neutral'}`}>
              {simulation.powered
                ? `LED acceso${Object.values(simulation.litLeds).filter(Boolean).length > 1 ? 'i' : ''}`
                : circuit.components.some((component) => component.kind === 'led')
                  ? 'LED spento'
                  : 'Circuito non alimentato'}
            </span>
            {simulation.warnings.map((warning) => (
              <span key={warning} className="sim-warning">
                {warning}
              </span>
            ))}
          </div>
        </div>
        {belowCanvas}
        <p className="muted sim-canvas-hint">
          {locked
            ? sessionState === 'running'
              ? 'Simulazione in esecuzione: circuito e firmware sono bloccati. Clicca un pulsante per commutare il LED e pubblicare l’evento sul broker, oppure metti in pausa/ripristina.'
              : 'Simulazione in pausa: circuito, firmware e interazioni sono sospesi. Premi RUN per riprendere o STOP per tornare al progetto.'
            : pendingPort
              ? 'Filo in corso: clicca o rilascia su un secondo pin per completarlo. Esc annulla.'
              : 'Per collegare un filo avvicina il puntatore a un pin e trascinalo su un altro pin (oppure clicca due pin). Trascina i componenti per spostarli, i fili per piegarli. Rotella per zoom.'}
        </p>
      </div>
      <WidgetInspector
        component={selectedComponent}
        wire={selectedWire}
        components={circuit.components}
        wires={circuit.wires}
        onResizeBreadboard={(next, wireIds) => {
          if (locked) {
            return;
          }
          const removed = new Set(wireIds);
          emitChange({
            ...circuit,
            components: circuit.components.map((component) =>
              component.id === next.id ? next : component,
            ),
            wires: circuit.wires.filter((wire) => !removed.has(wire.id)),
          });
          if (selectedWireId && removed.has(selectedWireId)) {
            setSelectedWireId(null);
          }
        }}
        onUpdate={(next) => {
          if (locked) {
            return;
          }
          emitChange({
            ...circuit,
            components: circuit.components.map((component) =>
              component.id === next.id ? next : component,
            ),
          });
        }}
        onUnseat={() => {
          if (locked || !selectedComponent) {
            return;
          }
          emitChange({
            ...circuit,
            components: unseatComponent(circuit.components, selectedComponent.id),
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
