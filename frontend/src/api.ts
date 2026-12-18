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

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set('Accept', 'application/json');
  if (init?.body && !headers.has('Content-Type')) {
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
    compatible?: boolean;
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

export function listFirmware(params: {
  hardware_id?: string;
  active?: boolean;
} = {}): Promise<FirmwareListResponse> {
  return request<FirmwareListResponse>(`/api/v1/firmware${queryString(params)}`);
}

export function createFirmware(payload: {
  hardware_id: string;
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
