import { robotfileYamlFromHeader } from './robotfileYaml';

export const PROJECT_FILE_NAMES = [
  'main.c',
  'robotfile.h',
  'broker_config.h',
  'bsp.h',
  'README.md',
] as const;

export type ProjectFileName = (typeof PROJECT_FILE_NAMES)[number];
export type SimulatorFiles = Record<string, string>;

export const DEFAULT_ACTIVE_FILE: ProjectFileName = 'main.c';

export const FILE_DESCRIPTIONS: Record<ProjectFileName, string> = {
  'main.c': 'Avvio, ciclo principale, logica GPIO e pubblicazione eventi del progetto.',
  'robotfile.h': 'Modifica il YAML direttamente: niente stringa C da editare a mano. Il file robotfile.h statico viene rigenerato solo quando lo YAML è valido.',
  'broker_config.h': 'Configurazione del server MQTT simulato: indirizzo, argomento e formato eventi.',
  'bsp.h': 'Interfaccia BSP (sola lettura): GPIO, temporizzatore, UART, sorveglianza anti-blocco e trasporto.',
  'README.md': 'Note del progetto, file inclusi e comportamento della simulazione.',
};

export const READ_ONLY_FILES: ReadonlySet<ProjectFileName> = new Set<ProjectFileName>([
  'bsp.h',
]);

export const BSP_HEADER = `#ifndef BSP_H
#define BSP_H

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>

typedef enum {
  BSP_GPIO_MODE_INPUT = 0,
  BSP_GPIO_MODE_OUTPUT = 1
} bsp_gpio_mode_t;

typedef enum {
  BSP_GPIO_LOW = 0,
  BSP_GPIO_HIGH = 1
} bsp_gpio_level_t;

void bsp_init(void);
void bsp_gpio_init(uint8_t pin, bsp_gpio_mode_t mode);
void bsp_gpio_write(uint8_t pin, bsp_gpio_level_t level);
bsp_gpio_level_t bsp_gpio_read(uint8_t pin);
void bsp_gpio_toggle(uint8_t pin);
uint32_t bsp_timer_ticks(void);
void bsp_timer_delay_ms(uint32_t milliseconds);
void bsp_watchdog_kick(void);
void bsp_uart_write(const char *text);
bool bsp_transport_poll_command(char *command, size_t capacity);
void bsp_transport_command_ack(const char *command, bool accepted);
void bsp_transport_command_result(const char *command, bool succeeded);
void bsp_telemetry_send(const char *channel, int32_t temperature_tenths, bool relay_on);

#endif
`;

export const BROKER_HOST = 'magicbox.local';
export const BROKER_PORT = 8883;
export const BROKER_TOPIC = 'magicbox/devices/serra-intelligente/events';
export const BROKER_EVENT_FORMAT = 'led value changed: new value=%d';

export const BROKER_CONFIG_HEADER = `#ifndef BROKER_CONFIG_H
#define BROKER_CONFIG_H

/*
 * Configurazione del broker del simulatore (test-lab).
 * Connessione MQTT over TLS sulla 8883; nessun segreto nel codice.
 */
#define BROKER_HOST "${BROKER_HOST}"
#define BROKER_PORT ${BROKER_PORT}
#define BROKER_TLS 1
#define BROKER_TOPIC "${BROKER_TOPIC}"
#define BROKER_LED_CHANGED_MESSAGE "led value changed"
#define BROKER_LED_VALUE_KEY "new value"

static const char BROKER_CONFIG_TOPIC[] = "${BROKER_TOPIC}";
static const char BROKER_EVENT_FORMAT[] = "${BROKER_EVENT_FORMAT}";

#endif
`;

const LEGACY_BROKER_CONFIG_MARKERS = [
  '#define BROKER_PORT 1883',
  '#define BROKER_TOPIC "sim/led/state"',
  'led value changed : new value=%d',
];

function isLegacyBrokerConfig(content: string): boolean {
  return LEGACY_BROKER_CONFIG_MARKERS.some((marker) => content.includes(marker));
}

const ROBOTFILE_DECLARATION_RE =
  /^[ \t]*static\s+const\s+char\s+ROBOTFILE_YAML\s*\[\]\s*=\s*"(?:[^"\\]|\\.)*"\s*;[ \t]*$/m;

function headerWithGuard(name: string, body: string): string {
  return `#ifndef ${name}\n#define ${name}\n\n${body.trim()}\n\n#endif\n`;
}

function stripHeaderGuard(source: string): string {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  let start = 0;
  let end = lines.length;
  while (start < end && lines[start].trim() === '') {
    start += 1;
  }
  while (end > start && lines[end - 1].trim() === '') {
    end -= 1;
  }
  if (start < end && /^#\s*ifndef\s+\w+_H\s*$/.test(lines[start])) {
    start += 1;
    if (start < end && /^#\s*define\s+\w+_H\s*$/.test(lines[start])) {
      start += 1;
    }
  }
  if (end > start && /^#\s*endif\b/.test(lines[end - 1])) {
    end -= 1;
  }
  return lines.slice(start, end).join('\n').trim();
}

export function readmeForProject(hardware: string, firmwareVersion: string): string {
  return `# Progetto simulatore ${hardware} ${firmwareVersion}

Firmware C11 per esecuzione diretta sull'hardware, senza sistema operativo, del simulatore di circuiti Device Manager.

## Compila e carica (VS Code)

1. Apri questa cartella in VS Code.
2. Nel terminale esegui \`make flash\` (scheda ${hardware}) oppure \`make flash HW=MOCK\` per la scheda virtuale di prova.
3. \`make run HW=MOCK\` avvia il firmware su questo computer; \`make doctor\` controlla gli strumenti installati.

In VS Code puoi anche usare **Terminale → Esegui attività di compilazione** (attività \`Firmware: flash\`).

## File del progetto

- \`src/main.c\`: avvio, ciclo principale, logica GPIO e pubblicazione degli eventi.
- \`src/robotfile.h\`: RobotFile YAML statico nella costante \`static const char ROBOTFILE_YAML[]\`.
- \`robotfile.yaml\`: lo stesso RobotFile in YAML, modificabile.
- \`include/broker_config.h\`: configurazione del server MQTT simulato (indirizzo, argomento e formato del messaggio).
- \`include/bsp.h\`: interfaccia BSP di sola lettura (GPIO, temporizzatore, UART, sorveglianza anti-blocco e trasporto).
- \`src/bsp.c\`: implementazione BSP per la scheda virtuale (MOCK) e punti di aggancio per le schede reali.
- \`AGENTS.md\`, \`.docs/\`, \`.agents/\`: istruzioni e documentazione per sviluppatori e assistenti AI.
- \`project.json\`: circuito e impostazioni per reimportare il progetto nel simulatore.
- \`README.md\`: questo documento.

## Comportamento della simulazione

- **RUN** avvia il firmware e rende il circuito interattivo.
- Cliccando il pulsante il LED cambia stato (acceso/spento).
- All’avvio **RUN** il simulatore mostra la connessione al server MQTT \`magicbox.local:8883\`
  (TLS, sessione di prova) e lo stato connesso nella pulsantiera.
- A ogni cambio del LED viene inviato un messaggio al server MQTT sull’argomento
  \`magicbox/devices/serra-intelligente/events\`: \`led value changed: new value=1\`
  oppure \`led value changed: new value=0\`. La console seriale indica chiaramente
  l’invio al server e il contenuto del messaggio pubblicato.
- **STOP** spegne il LED, azzera la simulazione e torna alla modalità di progetto.
- Nessuna credenziale o segreto deve essere salvato nei file del progetto.

## Esporta e importa il progetto

- **Esporta progetto** (simulatore) e **Scarica Boilerplate** (catalogo firmware) scaricano lo stesso pacchetto: stessa struttura, stessi file, stesso \`Makefile\`.
- Modifica \`src/main.c\`, \`robotfile.yaml\` (che rigenera \`src/robotfile.h\`), \`include/broker_config.h\` o \`README.md\`, poi usa **Importa progetto** nel simulatore.
- \`include/bsp.h\` è di sola lettura e viene normalizzato dal simulatore.
`;
}

const LEGACY_README_MARKERS = [
  'sim/led/state',
  'startup, superloop, logica GPIO e pubblicazione eventi.',
  'Firmware C11 bare-metal per il simulatore di circuiti Device Manager.',
  'Configurazione del broker simulato: host, topic e formato eventi.',
  'Contratto BSP (sola lettura): GPIO, timer, UART, watchdog e trasporto.',
  // Pre-package README (flat file list, no Makefile section).
  '- `bsp.h` è di sola lettura e viene normalizzato dal simulatore.',
];

function isLegacyReadme(content: string): boolean {
  return LEGACY_README_MARKERS.some((marker) => content.includes(marker));
}

export function deriveProjectFiles(
  code: string,
  hardware: string,
  firmwareVersion: string,
  existing?: SimulatorFiles,
): SimulatorFiles {
  const declarationMatch = code.match(ROBOTFILE_DECLARATION_RE);
  const declaration = declarationMatch?.[0].trim();
  let main = code;
  if (declarationMatch) {
    main = main.replace(declarationMatch[0], '#include "robotfile.h"');
  }
  if (!/^[ \t]*#\s*include\s+"robotfile\.h"/m.test(main)) {
    if (/^[ \t]*#\s*include\s+"bsp\.h"/m.test(main)) {
      main = main.replace(
        /^([ \t]*#\s*include\s+"bsp\.h"[ \t]*)$/m,
        '$1\n#include "robotfile.h"',
      );
    } else {
      main = `#include "robotfile.h"\n${main}`;
    }
  }
  if (!/^[ \t]*#\s*include\s+"broker_config\.h"/m.test(main)) {
    main = main.replace(
      /^([ \t]*#\s*include\s+"robotfile\.h"[ \t]*)$/m,
      '$1\n#include "broker_config.h"',
    );
  }

  const existingRobot = existing?.['robotfile.h'];
  const robotfile =
    declaration !== undefined
      ? headerWithGuard('ROBOTFILE_H', declaration)
      : existingRobot ??
        `#ifndef ROBOTFILE_H\n#define ROBOTFILE_H\n\n/* Nessuna dichiarazione ROBOTFILE_YAML trovata in main.c. */\n\n#endif\n`;
  const existingBroker = existing?.['broker_config.h'];
  const broker =
    existingBroker && !isLegacyBrokerConfig(existingBroker)
      ? existingBroker
      : BROKER_CONFIG_HEADER;
  const existingReadme = existing?.['README.md'];
  const readme =
    existingReadme && !isLegacyReadme(existingReadme)
      ? existingReadme
      : readmeForProject(hardware, firmwareVersion);

  return {
    'main.c': main,
    'robotfile.h': robotfile,
    'broker_config.h': broker,
    'bsp.h': BSP_HEADER,
    'README.md': readme,
  };
}

export function normalizeProjectFiles(
  files: SimulatorFiles | undefined,
  code: string,
  hardware: string,
  firmwareVersion: string,
): SimulatorFiles {
  if (
    files &&
    typeof files === 'object' &&
    typeof files['main.c'] === 'string'
  ) {
    const derived = deriveProjectFiles(code, hardware, firmwareVersion, files);
    let robotfile = files['robotfile.h'] ?? derived['robotfile.h'];
    if (files['robotfile.h'] !== undefined) {
      const existingState = robotfileYamlFromHeader(files['robotfile.h']);
      const derivedState = robotfileYamlFromHeader(derived['robotfile.h']);
      if (existingState.error && !derivedState.error) {
        robotfile = derived['robotfile.h'];
      }
    }
    return {
      ...derived,
      ...files,
      'robotfile.h': robotfile,
      'broker_config.h': derived['broker_config.h'],
      'README.md': derived['README.md'],
      'bsp.h': BSP_HEADER,
    };
  }
  return deriveProjectFiles(code, hardware, firmwareVersion);
}

export function composeFirmwareSource(files: SimulatorFiles): string {
  const main = (files['main.c'] ?? '')
    .replace(/^[ \t]*#\s*include\s+"robotfile\.h"[ \t]*\r?\n?/gm, '')
    .replace(/^[ \t]*#\s*include\s+"broker_config\.h"[ \t]*\r?\n?/gm, '');
  const robotfile = stripHeaderGuard(files['robotfile.h'] ?? '');
  const broker = stripHeaderGuard(files['broker_config.h'] ?? '');
  return [robotfile, broker, main].filter((part) => part.trim().length > 0).join('\n');
}
