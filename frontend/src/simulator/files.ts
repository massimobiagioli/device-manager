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
  'main.c': 'Startup, superloop, logica GPIO e pubblicazione eventi del progetto.',
  'robotfile.h': 'RobotFile YAML statico (static const char ROBOTFILE_YAML[]).',
  'broker_config.h': 'Configurazione del broker simulato: host, topic e formato eventi.',
  'bsp.h': 'Contratto BSP (sola lettura): GPIO, timer, UART, watchdog e trasporto.',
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

Firmware C11 bare-metal per il simulatore di circuiti Device Manager.

## File del progetto

- \`main.c\`: startup, superloop, logica GPIO e pubblicazione eventi.
- \`robotfile.h\`: RobotFile YAML statico nella costante \`static const char ROBOTFILE_YAML[]\`.
- \`broker_config.h\`: configurazione del broker simulato (host, topic, formato messaggio).
- \`bsp.h\`: contratto BSP di sola lettura (GPIO, timer, UART, watchdog, trasporto).
- \`README.md\`: questo documento.

## Comportamento della simulazione

- **RUN** avvia il firmware e rende il circuito interattivo.
- Cliccando il pulsante il LED cambia stato (acceso/spento).
- All’avvio **RUN** il simulatore mostra la connessione a \`MQTT broker magicbox.local:8883\`
  (TLS, sessione test-lab) e lo stato connesso nella pulsantiera.
- A ogni cambio LED viene inviato un messaggio al broker sul topic
  \`magicbox/devices/serra-intelligente/events\`: \`led value changed: new value=1\`
  oppure \`led value changed: new value=0\`. La console seriale indica chiaramente
  l’invio al broker e il payload pubblicato.
- **STOP** spegne il LED, azzera la simulazione e torna alla modalita progetto.
- Nessuna credenziale o segreto deve essere salvato nei file del progetto.
`;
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
    existingReadme && !existingReadme.includes('sim/led/state')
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
    return {
      ...derived,
      ...files,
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
