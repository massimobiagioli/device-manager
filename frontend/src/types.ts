export interface HealthResponse {
  status: string;
  checks: Record<string, { status: string; detail?: string }>;
  worker: { alive: boolean; status: string; last_seen_at?: string | null };
}

export interface FieldDefinition {
  key?: string;
  name?: string;
  type: 'string' | 'integer' | 'number' | 'boolean' | 'enum';
  required?: boolean;
  unit?: string;
  min?: number;
  max?: number;
  min_length?: number;
  max_length?: number;
  values?: Array<string | number | boolean>;
}

export interface ChannelDefinition {
  name: string;
  direction: string;
  qos: number;
  fields: FieldDefinition[];
}

export interface CommandDefinition {
  name: string;
  description?: string;
  timeout_s: number;
  params: FieldDefinition[];
}

export interface ParsedRobotFile {
  robotfile: string;
  name: string;
  description?: string;
  hardware: string;
  firmware_version: string;
  heartbeat_interval_s: number;
  channels: ChannelDefinition[];
  commands: CommandDefinition[];
}

export interface DescriptorMetadata {
  id: string;
  version: number;
  schema_version: string;
  hardware: string;
  firmware_version: string;
  content_hash: string;
  created_at: string;
  is_active: boolean;
}

export interface DescriptorDetail extends DescriptorMetadata {
  parsed: ParsedRobotFile;
}

export interface CommandSummary {
  id: string;
  name: string;
  status: string;
  issued_at: string;
  expires_at: string;
}

export interface HardwareItem {
  id: string;
  code: string;
  description: string;
  active: boolean;
}

export interface HardwareListResponse {
  items: HardwareItem[];
  total: number;
}

export interface FirmwareItem {
  id: string;
  hardware_id: string;
  hardware_code: string;
  code: string;
  version: string;
  description: string;
  active: boolean;
}

export interface FirmwareListResponse {
  items: FirmwareItem[];
  total: number;
}

export interface DeviceListItem {
  id: string;
  hardware_uid: string;
  name: string;
  hardware: string;
  firmware_version: string;
  is_virtual: boolean;
  firmware_code: string | null;
  status: 'active' | 'disabled';
  compatible?: boolean;
  online: boolean;
  state: string;
  last_seen_at: string | null;
  last_heartbeat_at: string | null;
  enrolled_at: string;
  updated_at: string;
  active_descriptor_id: string | null;
  descriptor_version: number | null;
}

export interface DeviceDetail extends DeviceListItem {
  active_descriptor: DescriptorDetail | null;
  last_command: CommandSummary | null;
  simulator_device_id: string | null;
}

export type DeviceSortField =
  | 'name'
  | 'hardware'
  | 'firmware_version'
  | 'status'
  | 'last_seen_at';

export type SortOrder = 'asc' | 'desc';

export interface DeviceListResponse {
  items: DeviceListItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface MessageItem {
  id: number;
  message_id: string;
  device_id: string | null;
  kind: string;
  channel: string | null;
  topic: string | null;
  payload: Record<string, unknown> | null;
  received_at: string;
  outcome: string;
  error: string | null;
}

export interface MessageListResponse {
  items: MessageItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface CommandDetail {
  id: string;
  device_id: string;
  descriptor_id: string | null;
  name: string;
  params: Record<string, unknown>;
  status: string;
  issued_by: string | null;
  issued_at: string;
  sent_at: string | null;
  acked_at: string | null;
  completed_at: string | null;
  expires_at: string;
  result: Record<string, unknown> | null;
  error: string | null;
  attempts: number;
  late_result: Record<string, unknown> | null;
  late_result_at: string | null;
  retry_of_id?: string | null;
  dispatch_attempts?: number;
}

export interface CommandAccepted {
  command_id: string;
  status: string;
  expires_at: string;
}

export interface CommandListResponse {
  items: CommandDetail[];
  total: number;
  limit: number;
  offset: number;
}

export interface ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
  errors?: Array<{ code?: string; message?: string; path?: string; loc?: string[]; msg?: string }>;
}


export interface MqttMonitorEvent {
  id: string;
  direction: 'in' | 'out';
  topic: string;
  kind: string | null;
  channel: string | null;
  payload: unknown;
  outcome: string;
  error: string | null;
  message_id: string | null;
  command_id: string | null;
  recorded_at: string;
}

export interface MqttMonitorHistoryResponse {
  items: MqttMonitorEvent[];
  has_more: boolean;
}
