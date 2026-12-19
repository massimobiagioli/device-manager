export type SimulatorLanguage = 'c';

export type ComponentKind =
  | 'breadboard'
  | 'board'
  | 'led'
  | 'resistor'
  | 'pushbutton'
  | 'power';

export type WidgetColor = 'red' | 'green' | 'blue' | 'yellow' | 'white';
export type BreadboardColor = 'white' | 'black' | 'blue';
export type ContactType = 'NO' | 'NC';
export type BoardColor = 'blue' | 'green' | 'black';
export type BreadboardOrientation = 'horizontal' | 'vertical';

/**
 * Editable properties of a palette widget. Every placed component keeps its
 * own properties object so the circuit and saved/promoted projects carry the
 * widget configuration (colour, resistance, voltage, contact type, ...).
 */
export interface WidgetProperties {
  color?: WidgetColor;
  breadboardColor?: BreadboardColor;
  resistanceOhm?: number;
  voltage?: number;
  contactType?: ContactType;
  boardColor?: BoardColor;
  rows?: number;
  columns?: number;
  orientation?: BreadboardOrientation;
  showLabels?: boolean;
}

export interface ComponentPinRef {
  componentId: string;
  portId: string;
}

/**
 * One physical breadboard hole. The breadboard owns the complete collection;
 * an occupied hole holds an external reference to a component pin, never a
 * copied component object or a mountedOn boolean on the component.
 */
export interface BreadboardHole {
  id: string;
  area: 'terminal' | 'rail';
  row?: number;
  column?: number;
  rail?: string;
  index?: number;
  occupant: ComponentPinRef | null;
}

export interface CircuitComponent {
  id: string;
  kind: ComponentKind;
  x: number;
  y: number;
  rotation: number;
  label?: string;
  hardware?: string;
  pressed?: boolean;
  properties?: WidgetProperties;
  /** Materialized hole collection; present on breadboard components. */
  holes?: BreadboardHole[];
}

export interface WireEndpoint {
  componentId: string;
  portId: string;
}

export interface WireBend {
  id: string;
  x: number;
  y: number;
}

export interface CircuitWire {
  id: string;
  from: WireEndpoint;
  to: WireEndpoint;
  color: string;
  bends?: WireBend[];
}

export interface CircuitState {
  components: CircuitComponent[];
  wires: CircuitWire[];
}

export interface SimulatorProject extends CircuitState {
  name: string;
  hardware: string;
  firmwareVersion: string;
  language: SimulatorLanguage;
  code: string;
  virtualDeviceId: string | null;
  files?: Record<string, string>;
}

export interface SimulatorTemplate {
  id: string;
  hardware: string;
  firmware_version: string;
  firmware_code: string | null;
  language: SimulatorLanguage;
  code: string;
  description: string;
  robotfile_name: string;
  hardware_description: string;
  firmware_description: string;
}

export interface SimulatorTemplateListResponse {
  items: SimulatorTemplate[];
  total: number;
}

export interface SimulatorCompileDiagnostic {
  line: number;
  column: number;
  severity: string;
  message: string;
}

export interface SimulatorCompileResult {
  success: boolean;
  language: SimulatorLanguage;
  diagnostics: SimulatorCompileDiagnostic[];
  artifact_id: string | null;
  checksum: string | null;
  size_bytes: number;
  compiler: string;
  simulated: boolean;
  compiled_at: string | null;
}

export interface SimulatorDevice {
  id: string;
  device_id: string;
  name: string;
  hardware_uid: string;
  hardware: string;
  firmware_version: string;
  firmware_code: string | null;
  is_virtual: boolean;
  language: SimulatorLanguage;
  code: string;
  circuit: CircuitState;
  compiled_checksum: string | null;
  compiled_size_bytes: number | null;
  flashed_checksum: string | null;
  flashed_at: string | null;
  status: string;
  online: boolean;
  compatible: boolean;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SimulatorDeviceListResponse {
  items: SimulatorDevice[];
  total: number;
}

export interface SimulatorFlashResponse {
  device: SimulatorDevice;
  compile: SimulatorCompileResult;
}

export interface SimulatorIngestResponse {
  kind: string;
  message_id: string;
  status: string;
  outcome: string;
  device_id: string;
  command_id?: string | null;
  command_status?: string | null;
  late?: boolean;
  error?: Record<string, unknown> | null;
}


export interface SimulatorAssistantStatus {
  provider: string;
  model: string | null;
  base_url?: string | null;
  ready: boolean;
  api_key_configured: boolean;
  error: string | null;
}

export interface SimulatorAssistantCompile {
  success: boolean;
  language: string;
  artifact_id: string | null;
  checksum: string | null;
  size_bytes: number;
  compiler: string;
  simulated: boolean;
}

export interface SimulatorAssistantProject {
  name: string;
  hardware: string;
  firmware_version: string;
  language: SimulatorLanguage;
  code: string;
  circuit: CircuitState;
}

export interface SimulatorAssistantResponse {
  provider: string;
  model: string;
  summary: string;
  notes: string[];
  proposal: SimulatorAssistantProject;
  compile: SimulatorAssistantCompile;
}

export interface SimulatorPlaybookKitItem {
  id: string;
  group: string;
  widget: string;
  label: string;
  detail: string;
  quantity: number;
  extra: boolean;
  color?: string | null;
  icon?: string;
}

export interface SimulatorPlaybookKitGroup {
  id: string;
  title: string;
  items: SimulatorPlaybookKitItem[];
}

export interface SimulatorPlaybookStepPart {
  widget: string;
  label: string;
  qty: number;
  icon: string;
}

export interface SimulatorPlaybookStep {
  n: number;
  id: string;
  phase: string;
  title: string;
  sub: string;
  parts: SimulatorPlaybookStepPart[];
  instruction: string;
  coords: string[];
  tip: string;
  checks: string[];
  visual: {
    visible: string[];
    new: string[];
    visibleWires: string[];
    newWires: string[];
  };
}

export interface SimulatorPlaybookResponse {
  playbook_id: string;
  project_key: string;
  revision: number;
  content_hash: string;
  robotfile_hash?: string | null;
  generated_at: string;
  project_name: string;
  hardware: string;
  hardware_label?: string;
  firmware_version: string;
  language: string;
  difficulty?: string;
  difficulty_level?: number;
  estimated_minutes?: number;
  estimated_time?: string;
  age_text?: string;
  page_count?: number;
  kit: SimulatorPlaybookKitGroup[];
  kit_count: number;
  extra_pieces: string[];
  warnings: string[];
  steps: SimulatorPlaybookStep[];
  steps_count: number;
  files?: Record<string, string>;
  html_url: string;
  pdf_url: string;
  pdf_filename: string;
  pdf_available: boolean;
  html_checksum: string;
  pdf_checksum: string;
  size_bytes: number;
  storage?: { backend: string; path: string };
  created?: boolean | null;
}
