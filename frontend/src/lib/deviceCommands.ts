import type { DeviceDetail } from '../types';

export type CommandBlockReason =
  | 'incompatible'
  | 'disabled'
  | 'offline'
  | 'no_descriptor'
  | 'no_commands';

export function deviceCommandBlockReason(device: DeviceDetail): CommandBlockReason | null {
  if (device.compatible === false) {
    return 'incompatible';
  }
  if (device.status === 'disabled') {
    return 'disabled';
  }
  if (!device.online) {
    return 'offline';
  }
  if (!device.active_descriptor) {
    return 'no_descriptor';
  }
  return null;
}

export function commandBlockMessage(reason: CommandBlockReason): string {
  switch (reason) {
    case 'incompatible':
      return 'Dispositivo non compatibile: hardware o firmware non sono attivi nel catalogo. I comandi restano bloccati finché non tornano attivi.';
    case 'disabled':
      return 'Dispositivo disabilitato: abilitalo per poter inviare nuovi comandi.';
    case 'offline':
      return 'Dispositivo offline: i comandi sono bloccati finché il dispositivo non torna online.';
    case 'no_descriptor':
      return 'Nessun descriptor attivo: non è possibile inviare comandi.';
    case 'no_commands':
      return 'Il descriptor attivo non dichiara comandi.';
  }
}
