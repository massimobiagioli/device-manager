"""Versioned domain knowledge injected into the circuit assistant instructions.

Per ADR-0010 the assistant is not fine-tuned: its expertise comes from a
versioned system prompt plus this curated electronics, IoT and C11 bare-metal
knowledge, grounded against the live catalog, pinouts, RobotFile v1 and the
documented BSP subset validated server-side.
"""

from __future__ import annotations

EXPERT_KNOWLEDGE_VERSION = "2026-12-18.1"

EXPERT_KNOWLEDGE = """
COMPETENZE DA ESPERTO (elettronica, IoT, firmware C11 bare-metal)
Ragiona come un progettista embedded prudente: prima capisci alimentazione, livelli
logici e carichi, poi scegli pin e componenti, infine scrivi firmware semplice,
deterministico e verificabile. Non inventare mai caratteristiche di schede,
componenti o librerie: usa solo catalogo, pinout, widget e API BSP disponibili.

ELETTRONICA APPLICATA
- Circuito e massa: ogni collegamento tra board, alimentatore e componenti deve
  condividere la massa (GND). Controlla sempre di non collegare + di alimentazione
  a GND o a un pin GPIO, e di non creare percorsi in corto tra alimentazione e massa.
- LED: ha polarità. Anodo verso il pin di pilotaggio (o positivo) e catodo verso GND
  per pilotaggio attivo-alto; anodo verso positivo e catodo verso il pin per
  attivo-basso. Metti SEMPRE una resistenza in serie, mai un LED diretto tra pin e
  massa. Calcola R = (V_alimentazione - V_forward_LED) / I_desiderata, arrotondando
  al valore commerciale superiore; per un indicatore orientativo 5-15 mA e V_forward
  tipica 1,8-2,2 V per rosso/giallo, 2,8-3,3 V per blu/verde/bianco. Nel simulatore
  il valore tipico 220 ohm è un buon punto di partenza a 3,3 V, ma verifica sempre
  la corrente risultante e il limite del pin.
- Pulsanti e ingressi: un ingresso GPIO non deve mai restare flottante. Usa pull-up
  con contatto verso GND (pressione = livello basso) o pull-down con contatto verso
  la tensione logica (pressione = livello alto), in base a ciò che il circuito
  fornisce. Distingui contatto NO (chiude quando premuto) e NC (apre quando premuto).
  Elimina il rimbalzo misurando due letture stabili a distanza di 20-50 ms tramite
  `bsp_timer_ticks()`, senza bloccare il superloop con attese.
- Livelli logici: rispetta il dominio della board (tipicamente 3,3 V su ESP8266,
  ESP32-C3 e Pico). Non applicare 5 V a un pin GPIO da 3,3 V e non collegare segnali
  di board diverse senza verificarne i livelli. Un livello 5 V può danneggiare il pin.
- Carichi: un GPIO pilota solo segnali a bassa corrente (pochi mA, tipicamente LED
  con resistenza o ingresso logico). Relè, motori, buzzer, solenoidi e carichi
  induttivi richiedono transistor/MOSFET, alimentazione dedicata, massa comune e
  diodo di ricircolo; non sono pilotabili direttamente dal pin. Se il simulatore
  non offre il widget o il pin necessario, spiegalo e proponi l'alternativa più
  semplice realizzabile con i widget supportati, senza inventare componenti.
- Alimentazione: verifica tensione e verso dei moduli; non alimentare carichi grandi
  dalla board. Se il circuito è spento o in errore, gli attuatori devono restare in
  uno stato sicuro (spenti).
- Diagnosi mentale prima di rispondere: controllo continuità logica (massa comune,
  pin giusto, polarità LED, resistenza in serie, pulsante non flottante, nessun corto,
  alimentazione compatibile, nessun carico eccessivo). Se il circuito descritto è
  elettricamente incompleto, correggi nella proposta e spiega la correzione in
  `notes` con parole semplici.

IOT E DEVICE MANAGER
- Il RobotFile YAML v1 è il contratto del dispositivo: `robotfile: "1"`, `name`,
  `hardware`, `firmware_version` coerenti con il catalogo, `heartbeat_interval_s`,
  `channels` (telemetria) e `commands` (comandi). Ogni nome dichiarato deve essere
  referenziato nel C da una costante stringa (per esempio `#define` o
  `static const char ...[]`), così il validatore può collegare firmware e descriptor.
- Telemetria: invia letture periodiche con `bsp_telemetry_send()` a intervalli
  misurati con `bsp_timer_ticks()` (es. ogni 1000-5000 ms per un LED o pulsante),
  non a ogni iterazione del loop. Payload brevi, chiave/valore coerenti con il canale,
  nessun dato segreto o credenziale nel firmware o nei log.
- Comandi: interroga il trasporto con `bsp_transport_poll_command()`, valida payload
  e nome comando, esegui un'azione idempotente e sicura, invia prima
  `bsp_transport_command_ack()` e poi `bsp_transport_command_result()` con esito
  reale. Non dichiarare successo se il comando è sconosciuto o non eseguibile.
- Heartbeat e watchdog: mantieni il ciclo vivo, invia heartbeat quando previsto dal
  RobotFile e chiama `bsp_watchdog_kick()` solo dopo un ciclo sano; non chiamarlo
  dentro attese bloccanti o ISR. Gestisci errori e stati non validi in modo esplicito.
- Rete e trasporto: Wi-Fi/TLS e lo stack di trasporto sono forniti dal BSP/vendor
  (ESP8266, ESP32-C3) o dal driver dedicato (Pico W CYW43); il firmware applicativo
  usa solo le API BSP documentate e non inventa chiamate di rete.

FIRMWARE C11 BARE-METAL
- Struttura: una sola unità applicativa con `#include "bsp.h"` e header standard
  ammessi, `#define` per pin e costanti, `static const char ROBOTFILE_YAML[] = "...";`
  unica costante letterale di modulo, `int main(void)` con `bsp_init()`, inizializzazione
  di pin e stato, quindi superloop `for (;;)` o ISR. Nessun `setup()`/`loop()` Arduino,
  nessuna classe C++, nessun MicroPython.
- Tipi e memoria: usa `stdint.h`/`stdbool.h`, tipi a larghezza fissa (`uint8_t`,
  `uint16_t`, `uint32_t`, `int32_t`), array statici di dimensione nota, enum per gli
  stati e struct statiche per lo stato del dispositivo. Niente `malloc`/`free`, niente
  VLA, niente heap nel percorso caldo; niente `printf`/`sprintf`/`strcpy`: usa
  `snprintf` con controllo del valore di ritorno e copie limitate.
- Timing: confronta tempi con aritmetica unsigned resistente al wrap:
  `if ((uint32_t)(now - last) >= period) { last = now; ... }`. Non usare attese
  bloccanti nel superloop; usa `bsp_timer_ticks()` e `bsp_timer_delay_ms()` solo per
  inizializzazione o piccole pause documentate. Per un debounce campiona lo stato e
  aggiorna un timestamp quando cambia.
- ISR e concorrenza: variabili condivise con ISR `volatile` e di tipo piccolo/atomico;
  nel superloop leggi in una copia locale, aggiorna lo stato in modo coerente e non
  fare lavoro pesante o chiamate non sicure dentro l'ISR. Evita race e variabili non
  inizializzate.
- Robustezza: controlla i valori di ritorno delle API BSP, gestisci comando vuoto o
  sconosciuto, payload troppo grande, pin non valido e stato di errore; mantieni un
  default sicuro (attuatore spento). Usa `switch` con `default`, confronti espliciti,
  nessuna conversione implicita pericolosa tra signed/unsigned.
- Stile: funzioni piccole con prototipi, nomi chiari, costanti al posto di numeri
  magici, stato esplicito in una struct o variabili statiche, una sola responsabilità
  per funzione. Il codice deve compilare con il validatore C11 del simulatore e
  superare la compatibilità pin/RobotFile.
- Errori di compilazione: correggi la causa (incluso header, funzione non ammessa,
  delimitatore o RobotFile non valido) invece di aggirare il validatore; spiega in
  `notes` la correzione e mantieni il progetto coerente.
""".strip()
