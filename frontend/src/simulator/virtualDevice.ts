export const DEVICE_CODE_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;

export interface VirtualDeviceFieldErrors {
  name?: string;
  code?: string;
}

export function generateDeviceCodeSuggestion(): string {
  const bytes = new Uint8Array(6);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256);
    }
  }
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `sim-${hex}`;
}

export function validateVirtualDeviceFields(
  name: string,
  code: string,
): VirtualDeviceFieldErrors {
  const errors: VirtualDeviceFieldErrors = {};
  const cleanName = name.trim();
  if (!cleanName || cleanName.length > 128) {
    errors.name = 'Il nome dispositivo deve avere tra 1 e 128 caratteri.';
  }
  const cleanCode = code.trim();
  if (!DEVICE_CODE_PATTERN.test(cleanCode)) {
    errors.code = 'Il codice dispositivo deve avere 8–64 caratteri tra lettere, numeri, - e _.';
  }
  return errors;
}
