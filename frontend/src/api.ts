import type {
  CircuitState,
  SimulatorAssistantResponse,
  SimulatorAssistantStatus,
  SimulatorCompileResult,
  SimulatorDevice,
  SimulatorDeviceListResponse,
  SimulatorFlashResponse,
  SimulatorIngestResponse,
  SimulatorPlaybookResponse,
  SimulatorTemplateListResponse,
} from './simulator/types';
import type {
  CommandAccepted,
  CommandDetail,
  CommandListResponse,
  DeviceDetail,
  DeviceListResponse,
  DeviceSortField,
  FirmwareItem,
  FirmwareListResponse,
  HardwareItem,
  HardwareListResponse,
  HealthResponse,
  MessageListResponse,
  MqttMonitorHistoryResponse,
  ProblemDetails,
  SortOrder,
} from './types';

const rawBase = import.meta.env.BASE_URL || '/';
const basePath = rawBase.endsWith('/') ? rawBase.slice(0, -1) : rawBase;

export const routerBasename = basePath || '/';

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${basePath}${normalized}`;
}

export class ApiError extends Error {
  status: number;
  code: string;
  problem: ProblemDetails;

  constructor(status: number, problem: ProblemDetails) {
    super(problem.detail || problem.title || `Request failed (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.code = problem.code || `http_${status}`;
    this.problem = problem;
  }
}

const ITALIAN_ERROR_MESSAGES: Record<string, string> = {
  device_not_found: 'Dispositivo non trovato.',
  device_incompatible: 'Il dispositivo non è compatibile con il catalogo attivo.',
  device_disabled: 'Il dispositivo è disabilitato.',
  device_offline: 'Il dispositivo è offline.',
  descriptor_missing: 'Il dispositivo non ha un descriptor attivo.',
  descriptor_invalid: 'Il descriptor attivo del dispositivo non è valido.',
  unknown_command: 'Il comando non è dichiarato nel descriptor attivo.',
  invalid_command: 'Il comando richiesto non è valido.',
  invalid_params: 'I parametri del comando non sono validi.',
  command_not_found: 'Comando non trovato.',
  command_not_retryable: 'Solo i comandi falliti o scaduti possono essere riprovati.',
  command_queue_unavailable:
    'La coda comandi non è disponibile: il comando non è stato inviato. Riprova tra poco.',
  hardware_exists: 'Esiste già un hardware con questo codice.',
  firmware_exists: 'Esiste già questo firmware per l’hardware selezionato.',
  firmware_code_exists: 'Esiste già un firmware con questo Codice.',
  invalid_firmware_code:
    'Codice firmware non valido: usa esattamente 6 caratteri alfanumerici (A-Z, 0-9).',
  hardware_not_found: 'Hardware non trovato.',
  firmware_not_found: 'Firmware non trovato. Aggiorna l’elenco.',
  invalid_code:
    'Codice hardware non valido: usa 2-64 caratteri tra lettere, numeri, underscore o trattino.',
  invalid_version: 'Versione firmware non valida: usa il formato SemVer MAJOR.MINOR.PATCH.',
  invalid_description: 'Descrizione non valida: massimo 512 caratteri.',
  invalid_request: 'Alcuni dati non sono validi: controlla i campi e riprova.',
  invalid_query: 'Filtri o parametri della richiesta non validi.',
  cross_origin_rejected: 'Origine della richiesta non ammessa. Ricarica la pagina e riprova.',
  csrf_validation_failed: 'Richiesta non valida o sessione scaduta. Ricarica la pagina e riprova.',
  payload_too_large: 'La richiesta è troppo grande.',
  dlq_unavailable: 'La coda dei messaggi non recapitati non è disponibile.',
  template_unavailable: 'Template firmware non disponibile: hardware o firmware non sono attivi.',
  compile_failed: 'Compilazione firmware fallita: correggi gli errori indicati.',
  simulator_device_not_found: 'Virtual device non trovato.',
  device_code_conflict: 'Esiste già un dispositivo con questo codice.',
  invalid_device_code:
    'Il codice dispositivo deve avere 8–64 caratteri tra lettere, numeri, - e _.',
  invalid_name: 'Nome dispositivo non valido.',
  invalid_circuit: 'Circuito non valido o troppo grande.',
  invalid_language: 'Linguaggio firmware non supportato.',
  promotion_failed: 'Promozione a virtual device non riuscita.',
  invalid_assistant_prompt: 'Scrivi una richiesta valida per l’assistente (massimo 4000 caratteri).',
  invalid_assistant_project:
    'Il progetto corrente non è valido per l’assistente: correggi i dati e riprova.',
  assistant_api_key_missing:
    'Chiave API DeepSeek non configurata: imposta DEEPSEEK_API_KEY nel file .env del servizio.',
  assistant_config_invalid:
    'Configurazione dell’assistente non valida: controlla config/assistant.yaml.',
  assistant_config_missing:
    'File di configurazione dell’assistente mancante: controlla config/assistant.yaml.',
  assistant_unavailable: 'Assistente AI non disponibile in questo momento. Riprova tra poco.',
  assistant_provider_error: 'DeepSeek ha restituito un errore. Riprova tra poco.',
  assistant_provider_bad_request:
    'DeepSeek ha rifiutato la richiesta: prova a riformularla o a ridurre il contesto.',
  assistant_provider_auth_error:
    'DeepSeek ha rifiutato la chiave API o il credito non è sufficiente. Verifica DEEPSEEK_API_KEY.',
  assistant_provider_unavailable:
    'Impossibile raggiungere DeepSeek in questo momento. Riprova tra poco.',
  assistant_rate_limited: 'DeepSeek ha limitato le richieste: riprova tra poco.',
  assistant_timeout: 'L’assistente non ha risposto in tempo: riprova con una richiesta più breve.',
  assistant_request_too_large:
    'Il contesto inviato è troppo grande: riduci progetto o allegato e riprova.',
  assistant_invalid_proposal:
    'L’assistente non ha prodotto una proposta valida per il simulatore. Riprova con una richiesta più specifica.',
  assistant_catalog_empty:
    'Nessun template hardware/firmware attivo disponibile per l’assistente.',
  attachment_type_not_allowed:
    'Formato allegato non supportato. Sono ammessi: .txt, .md, .pdf, .png, .jpg, .jpeg, .webp.',
  attachment_too_large: 'L’allegato supera la dimensione massima consentita (5 MB).',
  attachment_invalid: 'L’allegato non è valido o non è leggibile.',
  attachment_count_exceeded: 'Puoi allegare al massimo 3 file per richiesta.',
  playbook_invalid_project:
    'Il circuito non è compatibile con hardware, firmware e RobotFile statico: correggi gli errori e riprova.',
  playbook_storage_unavailable:
    'Impossibile salvare il Playbook nello storage MagicBox. Riprova tra poco.',
  playbook_not_found: 'Playbook non trovato o rimosso.',
  playbook_device_not_found: 'Virtual device del Playbook non trovato.',
  boilerplate_template_unavailable:
    'Il template del Boilerplate firmware non è disponibile sul server.',
};

export function apiErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return ITALIAN_ERROR_MESSAGES[error.code] || error.message || fallback;
  }
  return fallback;
}

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set('Accept', 'application/json');
  if (init?.body && !headers.has('Content-Type') && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  const method = (init?.method || 'GET').toUpperCase();
  if (!SAFE_METHODS.has(method)) {
    headers.set('X-Device-Manager-CSRF', '1');
  }
  let response: Response;
  try {
    response = await fetch(apiUrl(path), { credentials: 'same-origin', ...init, headers });
  } catch {
    throw new ApiError(0, {
      title: 'Backend non raggiungibile',
      detail: 'Impossibile contattare il servizio. Controlla la connessione e riprova.',
      code: 'network_error',
    });
  }
  if (!response.ok) {
    let problem: ProblemDetails = {};
    try {
      const parsed = (await response.json()) as ProblemDetails;
      if (parsed && typeof parsed === 'object') {
        problem = parsed;
      }
    } catch {
      problem = {};
    }
    throw new ApiError(response.status, problem);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function queryString(params: object): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value));
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/health');
}

export function listDevices(
  params: {
    status?: string;
    online?: boolean;
    hardware?: string;
    firmware_version?: string;
    is_virtual?: boolean;
    compatible?: boolean;
    q?: string;
    sort?: DeviceSortField;
    order?: SortOrder;
    limit?: number;
    offset?: number;
  } = {},
): Promise<DeviceListResponse> {
  return request<DeviceListResponse>(`/api/v1/devices${queryString(params)}`);
}

export function getDevice(id: string): Promise<DeviceDetail> {
  return request<DeviceDetail>(`/api/v1/devices/${encodeURIComponent(id)}`);
}

export function patchDeviceStatus(
  id: string,
  status: 'active' | 'disabled',
): Promise<DeviceDetail> {
  return request<DeviceDetail>(`/api/v1/devices/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  });
}

export function listMessages(
  id: string,
  params: {
    kind?: string;
    channel?: string;
    outcome?: string;
    limit?: number;
    offset?: number;
  } = {},
): Promise<MessageListResponse> {
  return request<MessageListResponse>(
    `/api/v1/devices/${encodeURIComponent(id)}/messages${queryString(params)}`,
  );
}

export function listMqttMonitor(
  id: string,
  params: { limit?: number; before_id?: string | number } = {},
): Promise<MqttMonitorHistoryResponse> {
  return request<MqttMonitorHistoryResponse>(
    `/api/v1/devices/${encodeURIComponent(id)}/mqtt-monitor${queryString(params)}`,
  );
}

export function mqttMonitorStreamUrl(id: string, afterId?: string | null): string {
  const suffix = afterId ? `?after_id=${encodeURIComponent(afterId)}` : '';
  return apiUrl(
    `/api/v1/devices/${encodeURIComponent(id)}/mqtt-monitor/stream${suffix}`,
  );
}

export function robotfileDownloadUrl(deviceId: string, descriptorId: string): string {
  return apiUrl(
    `/api/v1/devices/${encodeURIComponent(deviceId)}/descriptors/${encodeURIComponent(
      descriptorId,
    )}/robotfile`,
  );
}

export async function getRobotfile(deviceId: string, descriptorId: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(robotfileDownloadUrl(deviceId, descriptorId), {
      credentials: 'same-origin',
      headers: { Accept: 'application/yaml, text/yaml, text/plain' },
    });
  } catch {
    throw new ApiError(0, {
      title: 'Backend non raggiungibile',
      detail: 'Impossibile contattare il servizio. Controlla la connessione e riprova.',
      code: 'network_error',
    });
  }
  if (!response.ok) {
    let problem: ProblemDetails = {};
    try {
      const parsed = (await response.json()) as ProblemDetails;
      if (parsed && typeof parsed === 'object') {
        problem = parsed;
      }
    } catch {
      problem = {};
    }
    throw new ApiError(response.status, problem);
  }
  return response.text();
}

export function createCommand(
  id: string,
  payload: { name: string; params: Record<string, unknown> },
): Promise<CommandAccepted> {
  return request<CommandAccepted>(`/api/v1/devices/${encodeURIComponent(id)}/commands`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listCommands(
  id: string,
  params: { status?: string; limit?: number; offset?: number } = {},
): Promise<CommandListResponse> {
  return request<CommandListResponse>(
    `/api/v1/devices/${encodeURIComponent(id)}/commands${queryString(params)}`,
  );
}

export function getCommand(id: string): Promise<CommandDetail> {
  return request<CommandDetail>(`/api/v1/commands/${encodeURIComponent(id)}`);
}


export function retryCommand(id: string): Promise<CommandAccepted> {
  return request<CommandAccepted>(`/api/v1/commands/${encodeURIComponent(id)}/retry`, {
    method: 'POST',
  });
}

export function listHardware(active?: boolean): Promise<HardwareListResponse> {
  return request<HardwareListResponse>(
    `/api/v1/hardware${queryString({ active: active === undefined ? undefined : active })}`,
  );
}

export function createHardware(payload: {
  code: string;
  description: string;
  active: boolean;
}): Promise<HardwareItem> {
  return request<HardwareItem>('/api/v1/hardware', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function updateHardware(
  id: string,
  payload: { code?: string; description?: string; active?: boolean },
): Promise<HardwareItem> {
  return request<HardwareItem>(`/api/v1/hardware/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export function deleteHardware(id: string): Promise<void> {
  return request<void>(`/api/v1/hardware/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function listFirmware(params: {
  hardware_id?: string;
  active?: boolean;
} = {}): Promise<FirmwareListResponse> {
  return request<FirmwareListResponse>(`/api/v1/firmware${queryString(params)}`);
}

export function createFirmware(payload: {
  hardware_id: string;
  code: string;
  version: string;
  description: string;
  active: boolean;
}): Promise<FirmwareItem> {
  return request<FirmwareItem>('/api/v1/firmware', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function updateFirmware(
  id: string,
  payload: { version?: string; description?: string; active?: boolean },
): Promise<FirmwareItem> {
  return request<FirmwareItem>(`/api/v1/firmware/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export function deleteFirmware(id: string): Promise<void> {
  return request<void>(`/api/v1/firmware/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

function safeFilename(value: string, fallback: string): string {
  const cleaned = value.replace(/[^A-Za-z0-9._-]+/g, '_').replace(/^[._]+/, '');
  return cleaned || fallback;
}

function attachmentFilename(header: string | null, fallback: string): string {
  if (!header) {
    return fallback;
  }
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8?.[1]) {
    try {
      return safeFilename(decodeURIComponent(utf8[1].trim().replace(/^"|"$/g, '')), fallback);
    } catch {
      return safeFilename(utf8[1], fallback);
    }
  }
  const quoted = /filename="([^"]+)"/i.exec(header);
  if (quoted?.[1]) {
    return safeFilename(quoted[1], fallback);
  }
  const plain = /filename=([^;]+)/i.exec(header);
  if (plain?.[1]) {
    return safeFilename(plain[1].trim(), fallback);
  }
  return fallback;
}

async function downloadZip(
  path: string,
  init: RequestInit,
  fallbackFilename: string,
  failureDetail: string,
): Promise<{ blob: Blob; filename: string }> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      credentials: 'same-origin',
      ...init,
    });
  } catch {
    throw new ApiError(0, {
      title: 'Backend non raggiungibile',
      detail: 'Impossibile contattare il servizio. Controlla la connessione e riprova.',
      code: 'network_error',
    });
  }
  if (!response.ok) {
    let problem: ProblemDetails = {};
    try {
      const parsed = (await response.json()) as ProblemDetails;
      if (parsed && typeof parsed === 'object') {
        problem = parsed;
      }
    } catch {
      problem = {};
    }
    if (!problem.code && !problem.detail) {
      problem = {
        title: 'Errore download',
        detail: failureDetail,
        code: `http_${response.status}`,
      };
    }
    throw new ApiError(response.status, problem);
  }
  const blob = await response.blob();
  const filename = attachmentFilename(
    response.headers.get('Content-Disposition'),
    safeFilename(fallbackFilename, 'progetto.zip'),
  );
  return { blob, filename };
}

export function downloadFirmwareBoilerplate(
  id: string,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string }> {
  return downloadZip(
    `/api/v1/firmware/${encodeURIComponent(id)}/boilerplate`,
    { headers: { Accept: 'application/zip' } },
    fallbackFilename,
    'Errore nel download del Boilerplate firmware. Riprova.',
  );
}

export interface SimulatorProjectPackagePayload {
  name: string;
  hardware: string;
  firmware_version: string;
  language: 'c';
  virtual_device_id: string | null;
  components: unknown[];
  wires: unknown[];
  files: Record<string, string>;
  robotfile_yaml: string;
}

/** Same package as the firmware boilerplate, built server-side from the simulator project. */
export function downloadSimulatorProjectPackage(
  payload: SimulatorProjectPackagePayload,
  fallbackFilename: string,
): Promise<{ blob: Blob; filename: string }> {
  return downloadZip(
    '/api/v1/simulator/project-package',
    {
      method: 'POST',
      headers: {
        Accept: 'application/zip',
        'Content-Type': 'application/json',
        'X-Device-Manager-CSRF': '1',
      },
      body: JSON.stringify(payload),
    },
    fallbackFilename,
    'Errore nella creazione del pacchetto progetto. Riprova.',
  );
}

export function getSimulatorTemplates(): Promise<SimulatorTemplateListResponse> {
  return request<SimulatorTemplateListResponse>('/api/v1/simulator/templates');
}

export function compileSimulatorFirmware(payload: {
  hardware: string;
  firmware_version: string;
  language: string;
  code: string;
  circuit: CircuitState;
}): Promise<SimulatorCompileResult> {
  return request<SimulatorCompileResult>('/api/v1/simulator/compile', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listSimulatorDevices(): Promise<SimulatorDeviceListResponse> {
  return request<SimulatorDeviceListResponse>('/api/v1/simulator/devices');
}

export function promoteSimulatorDevice(payload: {
  name: string;
  hardware_uid?: string;
  hardware: string;
  firmware_version: string;
  language: string;
  code: string;
  circuit: CircuitState;
}): Promise<SimulatorDevice> {
  return request<SimulatorDevice>('/api/v1/simulator/devices', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getSimulatorDevice(id: string): Promise<SimulatorDevice> {
  return request<SimulatorDevice>(`/api/v1/simulator/devices/${encodeURIComponent(id)}`);
}

export function simulatorIngest(
  id: string,
  payload: {
    kind: 'heartbeat' | 'channel_data' | 'command_ack' | 'command_result';
    channel?: string;
    payload?: Record<string, unknown>;
    command_id?: string;
    status?: string;
    reason?: string;
    result?: Record<string, unknown>;
    error?: string;
  },
): Promise<SimulatorIngestResponse> {
  return request<SimulatorIngestResponse>(
    `/api/v1/simulator/devices/${encodeURIComponent(id)}/ingest`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export function flashSimulatorDevice(
  id: string,
  payload: {
    language: string;
    code: string;
    circuit?: CircuitState;
  },
): Promise<SimulatorFlashResponse> {
  return request<SimulatorFlashResponse>(
    `/api/v1/simulator/devices/${encodeURIComponent(id)}/flash`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}


export function getSimulatorAssistantStatus(): Promise<SimulatorAssistantStatus> {
  return request<SimulatorAssistantStatus>('/api/v1/simulator/assistant/status');
}

export function proposeSimulatorAssistant(
  formData: FormData,
): Promise<SimulatorAssistantResponse> {
  return request<SimulatorAssistantResponse>('/api/v1/simulator/assistant/propose', {
    method: 'POST',
    body: formData,
  });
}


export function createSimulatorPlaybook(payload: {
  name: string;
  hardware: string;
  firmware_version: string;
  language: string;
  code: string;
  components: CircuitState['components'];
  wires: CircuitState['wires'];
  simulator_device_id?: string | null;
}): Promise<SimulatorPlaybookResponse> {
  return request<SimulatorPlaybookResponse>('/api/v1/simulator/playbook', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}
