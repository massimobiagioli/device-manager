import { describe, expect, it } from 'vitest';
import {
  FILE_DESCRIPTIONS,
  deriveProjectFiles,
  readmeForProject,
} from './files';

const CODE =
  '#include <stdint.h>\n#include "bsp.h"\nstatic const char ROBOTFILE_YAML[] = "robotfile: \\"1\\"\\nname: sim-esp8266\\n";\nint main(void) { for (;;) { } return 0; }\n';

describe('testi italiani dei file di progetto', () => {
  it('genera README e descrizioni interamente in italiano', () => {
    const readme = readmeForProject('ESP8266', '1.0.0');
    expect(readme).toContain(
      "- `src/main.c`: avvio, ciclo principale, logica GPIO e pubblicazione degli eventi.",
    );
    expect(readme).toContain(
      "- `include/broker_config.h`: configurazione del server MQTT simulato (indirizzo, argomento e formato del messaggio).",
    );
    expect(readme).toContain('`make flash` (scheda ESP8266)');
    expect(readme).toContain('`make flash HW=MOCK`');
    expect(readme).toContain(
      "Firmware C11 per esecuzione diretta sull'hardware, senza sistema operativo",
    );
    expect(readme).toContain('torna alla modalità di progetto.');
    expect(readme).not.toMatch(
      /\b(startup|superloop|bare-metal|host|topic|payload|watchdog)\b/i,
    );
    expect(FILE_DESCRIPTIONS['main.c']).toBe(
      'Avvio, ciclo principale, logica GPIO e pubblicazione eventi del progetto.',
    );
    expect(FILE_DESCRIPTIONS['broker_config.h']).toBe(
      'Configurazione del server MQTT simulato: indirizzo, argomento e formato eventi.',
    );
    expect(FILE_DESCRIPTIONS['bsp.h']).toBe(
      'Interfaccia BSP (sola lettura): GPIO, temporizzatore, UART, sorveglianza anti-blocco e trasporto.',
    );
  });

  it('sostituisce il vecchio README generato ma conserva quello modificato', () => {
    const oldGenerated = [
      '# Progetto simulatore ESP8266 1.0.0',
      '',
      'Firmware C11 bare-metal per il simulatore di circuiti Device Manager.',
      '',
      '- `main.c`: startup, superloop, logica GPIO e pubblicazione eventi.',
    ].join('\n');
    const migrated = deriveProjectFiles(CODE, 'ESP8266', '1.0.0', {
      'README.md': oldGenerated,
    });
    expect(migrated['README.md']).toContain('avvio, ciclo principale');
    expect(migrated['README.md']).not.toContain('startup, superloop');

    const custom = '# Note personalizzate\n\nQuesto README è stato modificato a mano.';
    const preserved = deriveProjectFiles(CODE, 'ESP8266', '1.0.0', {
      'README.md': custom,
    });
    expect(preserved['README.md']).toBe(custom);
  });
});
