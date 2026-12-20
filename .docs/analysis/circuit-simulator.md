# Circuit simulator RAD/IDE

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner request for a circuit simulator as a new
menu entry with palette drag & drop, breadboard/hardware boards, zoom/rotate/
wiring, firmware editor with version templates and precompilation, promotion
to a virtual device exchanging messages, and a guided Flash wizard.

## Scope and safety

This is a **test-lab virtual simulator**. It simulates circuits and firmware in
the browser/backend, compiles firmware with a deterministic virtual compiler
(no cross-compiler toolchain is installed) and flashes only a **virtual
device** registered in the test-lab registry. It never programs physical
hardware; real-device/OTA flashing remains out of scope and NO-GO until Gate P
and owner/security sign-off.

## Operator experience

- New sidebar entry **Simulatore** under `Operatività` (`/simulator`).
- Project bar: project name and firmware template selector. Selecting a
  template (catalog hardware/firmware version) preloads its C11 bare-metal
  source code containing the static `static const char ROBOTFILE_YAML[]`
  literal and synchronizes the board label on the canvas. Legacy C++/Arduino/
  MicroPython projects are blocked with a clear Italian banner and **Rigenera
  dal template C bare-metal** action.
- **Pulsantiera RUN / STOP** (specifica UI/UX Rijsbergen
  `.docs/analysis/simulator-run-stop-panel.md`): sempre visibile nella barra
  progetto, non è un widget del circuito e non viene salvata nel progetto.
  - Stati `Pronta` (LED grigio, `00:00`), `In esecuzione` (LED verde, timer
    attivo), `In pausa` (LED ambra, timer fermo); gruppo accessibile
    `Pulsantiera di simulazione: pronta / in esecuzione / in pausa`.
  - Pulsanti **RUN** (verde, icona play) e **STOP** (rosso, icona quadrato) con
    etichette visibili esatte, tooltip italiani, `aria-keyshortcuts` e stati
    `disabled` nativi: RUN disabilitato in esecuzione o con problemi bloccanti,
    STOP disabilitato da fermo; tooltip `Avvia simulazione (Ctrl+Invio)`,
    `Riprendi simulazione (Ctrl+Invio)`, `Simulazione in esecuzione`,
    `Arresta simulazione (Ctrl+Shift+Invio)`, `Simulazione già arrestata`,
    `Correggi i problemi bloccanti`.
  - RUN da fermo valida/compila il firmware (usa il risultato di compilazione
    già valido se presente), apre la Console seriale se non disattivata, avvia
    il timer ancorato a `Date.now()` e annuncia `Simulazione avviata`. Se la
    compilazione fallisce non avvia nulla, apre **Problemi**, porta il focus sul
    primo errore e mostra un `role="alert"`. RUN in pausa riprende senza
    ricompilare né azzerare tempo/log (`Simulazione ripresa`). STOP riporta in
    modalità progetto, azzera timer/stato simulato/log, mantiene circuito e
    firmware, disabilita i comandi del virtual device fino al RUN successivo e
    annuncia `Simulazione arrestata`; nessuna conferma.
  - Chip canvas durante la sessione (nascosto da fermo): `In esecuzione` con
    `Pausa` e `Ripristina`; in pausa `In pausa` con `Riprendi` (`aria-pressed`)
    e `Ripristina`; bordo canvas blu in esecuzione, ambra in pausa. Pausa
    congela timer e interazioni; Ripristina azzera tempo/stato, riscrive il log
    con `Simulazione ripristinata · tempo 00:00` e torna in esecuzione.
  - Scorciatoie globali `Ctrl/Cmd+Invio` (RUN/riprendi, no-op in esecuzione) e
    `Ctrl/Cmd+Shift+Invio` (STOP solo se attivo); `Esc` non arresta la sessione.
  - Modifiche bloccate in esecuzione/pausa: palette, drag, wiring, rotazione,
    eliminazione, editor firmware, template, nome progetto e `Carica esempio`
    sono disabilitati/bloccati; i pulsanti del circuito sono interagibili solo
    in esecuzione (in pausa sono congelati).
  - Virtual device: `Offline · premi RUN per interagire` da fermo,
    `Online · simulazione in esecuzione` in esecuzione, `In pausa · simulazione
    sospesa` in pausa; heartbeat, telemetria, relè e risposte ai comandi
    disabilitati fuori dall'esecuzione con motivo italiano.
  - Problemi: pannello dedicato con errori/avvisi di compilazione, focus sul
    primo errore; Console seriale: output e messaggi con opzione `Apri console
    all'avvio`.
  - Responsive: progetto/pulsantiera vanno a capo sotto 1100 px; a ≤900 px
    pulsantiera full width, pulsanti alti 44 px fino a 132 px, stato/timer
    visibili; nessun overflow a 1280/1024/768/390 px.
- Circuit workspace:
  - Palette (drag & drop onto canvas, or click to add): Breadboard, hardware
    boards from active catalog templates (ESP8266, RPI_PICO, ESP32_C3), LED,
    Resistenza, Pulsante, Alimentazione.
  - Select/move components by dragging, rotate 90° (toolbar or `R`), delete
    component/wire (toolbar or Delete/Backspace), pan canvas by dragging the
    background, zoom with buttons/wheel/reset (50%–200%).
  - Wiring mode: click two ports to create a wire (after completion the app
    returns to select mode with the new wire selected); Esc cancels in wiring
    mode; wires are selectable/deletable and colored.
  - **Fili elastici**: in modalità Seleziona, trascinando il corpo di un filo
    lo si tende e si crea una piega nel punto del puntatore (snap 5 px); il filo
    segue il trascinamento con curva morbida attraverso le pieghe. Il filo
    selezionato mostra maniglie circolari su ogni piega (trascinabili col
    mouse, con frecce ±10 px, Maiusc+frecce ±2 px, Canc/Backspace rimuove la
    piega, doppio clic rimuove la piega) e un punto `+` centrale per aggiungere
    una piega. Il pannello **Proprietà filo** permette di cambiare il colore
    (Blu, Rosso, Verde, Giallo, Viola, Azzurro), aggiungere una piega al punto
    medio, rimuovere singole pieghe, raddrizzare il filo ed eliminarlo. Le
    pieghe e il colore sono salvati nel progetto, nel payload di promozione e
    nel Flash.
  - Solver: graph continuity over wires, breadboard strips (A row/B row),
    resistor/button internals; detects short circuit, LED lit with series
    resistor, LED without resistor warning, open/unpowered circuit; pushbutton
    is clickable to open/close its contact.
  - `Carica esempio` restores a starter circuit with board, breadboard,
    resistor, LED and pushbutton wired so the LED is lit.
- **Widget della palette e proprietà**: ogni componente trascinato o aggiunto
  dalla palette è un widget con un proprio oggetto `properties` persistito nel
  progetto (browser storage, payload di promozione e Flash) e un pannello
  dedicato **Proprietà widget** (selezionando il widget nel circuito):
  - LED: colore (Rosso, Verde, Blu, Giallo, Bianco) applicato al componente
    sia spento sia acceso, con alone pulsante quando è alimentato; nome
    personalizzabile.
  - Resistenza: valore in ohm (input numerico con validazione 1..1.000.000 e
    preset 220 Ω, 330 Ω, 1 kΩ, 10 kΩ); il nome automatico si aggiorna con il
    valore, un nome personalizzato viene mantenuto; valore non valido (≤ 0)
    mostra un avviso di simulazione.
  - Pulsante: colore capsula (Rosso, Verde, Blu, Giallo, Bianco), tipo contatto
    NA (normalmente aperto) o NC (normalmente chiuso, chiuso a riposo e aperto
    premendo) con badge NC sul widget; il solver usa il tipo di contatto.
  - Alimentazione: tensione 3.3 V o 5 V mostrata nel widget e nel nome
    automatico.
  - Breadboard: colore corpo (Bianca, Nera, Blu); connessioni delle strisce
    invariate.
  - Board: colore scheda (Blu classico, Verde, Nero); il modello hardware resta
    sincronizzato con il template firmware selezionato in alto.
  - Tutti i widget hanno il campo **Nome widget**, **Ruota 90°**, **Elimina
    widget** e **Ripristina proprietà**; i componenti salvati con versioni
    precedenti senza `properties` vengono normalizzati con i valori di default.
- Firmware editor: line-numbered dark editor with Tab support and Ctrl+Enter
  compile; diagnostics listed with line/column; `Compila` button calls the
  backend compiler. Compiler result shows artifact id, size and checksum and
  is clearly marked as virtual compiler (test-lab).
- Virtual device panel:
  - `Promuovi a virtual device` validates the full project compatibility
    (active catalog hardware/firmware, matching board, valid pins, static
    `ROBOTFILE_YAML` matching hardware/firmware and referenced by firmware) and
    registers the circuit as a real registry device using the extracted static
    RobotFile (`telemetry`, `set_relay`, `read_sensor`), with an internal
    credential hash and an initial trusted heartbeat making it online.
  - Select an existing virtual device to restore name, hardware/firmware,
    code, circuit and binding.
  - Interact in-place: send heartbeat, send telemetry (temperature + relay
    switch), view incoming commands (polls commands/messages), confirm/reject
    a command (command_ack) and send success/failure result (command_result),
    view recent backend messages. Device appears in Dispositivi and has a link
    to its DevicePage. `set_relay` result updates the relay switch.
- Flash wizard (`Flash` button):
  1. **Verifica**: board, firmware version, language, circuit summary and
     active template check; explicit virtual Flash note.
  2. **Compila**: compiles firmware, shows success/checksum or diagnostics;
     Next disabled until successful.
  3. **Destinazione**: choose compatible existing virtual device or create a
     new one from the project.
  4. **Flash**: uploads artifact metadata/code/circuit to the virtual device,
     refreshes heartbeat, shows checksum/size and completion. No physical
     hardware is flashed.

## Backend

- Migration `0008_simulator_devices` adds `simulator_devices` linked 1:1 to
  `devices` (project code, circuit JSON, language, compiled/flashed checksums,
  flashed_at, timestamps).
- `app/simulator/templates.py`: deterministic C11 bare-metal project templates
  per active catalog hardware/firmware with embedded static
  `static const char ROBOTFILE_YAML[] = "..."`, `int main(void)` superloop,
  minimal `bsp.h` GPIO/timer/transport calls and watchdog.
- `app/simulator/c_source.py`: deterministic C11 subset lexer/validator
  (rejects Arduino, C++ and MicroPython; validates headers, delimiters, main
  loop, allowed BSP/libc calls, no heap/unsafe printf, resolves pin defines).
- `app/simulator/robotfile.py`: lexer extractor enforcing exactly one top-level
  static C literal `static const char ROBOTFILE_YAML[] = "..."` (YAML v1, no
  JSON/dynamic/nested/duplicate).
- BSP/hardware boundary: `bsp.h` exposes only GPIO/timer/UART/watchdog/Device
  Manager transport; ESP8266/ESP32-C3 Wi-Fi/TLS remain vendor/ROM and Pico W
  CYW43 needs its dedicated driver. Real `.bin`/`.uf2` cross toolchain is out of
  scope; Flash remains virtual until Gate P/toolchain approval.
- `app/simulator/boards.py`: board pinout aliases and component ports.
- `app/simulator/compatibility.py`: catalog/board/pin/firmware/descriptor
  coherence validation shared by compile, promotion, Flash and assistant.
- `app/simulator/compiler.py`: virtual C11 bare-metal compiler
  (`device-manager-simc-1`): accepts only `language: "c"`; Arduino/C++/
  MicroPython rejected with Italian diagnostics including line/column;
  checksum/size/artifact id for the virtual Flash artifact.
- `app/simulator/service.py`: template lookup, compile, promote (existing
  `enroll` service with source-constructed envelope; internal token hash kept,
  plaintext never returned), trusted heartbeat/ingest, Flash update, listing
  with live online/compatibility view.
- Trusted simulator ingress: `authenticate_device(..., trusted=True)` bypass is
  reserved for server-side simulator endpoints acting on a registered
  `SimulatorDevice`; MQTT/RabbitMQ ingest paths keep token enforcement
  unchanged. Simulator endpoints reuse normal `heartbeat`,
  `ingest_channel_data`, `apply_command_ack`, `apply_command_result` services
  and write normal `messages`/`commands` rows.
- API:
  - `GET /api/v1/simulator/templates`
  - `POST /api/v1/simulator/compile`
  - `GET/POST /api/v1/simulator/devices`
  - `GET /api/v1/simulator/devices/{id}`
  - `POST /api/v1/simulator/devices/{id}/ingest`
  - `POST /api/v1/simulator/devices/{id}/flash`
- CSRF/Origin/body-limit middleware applies to all POST endpoints; invalid
  catalog/template, compile errors, missing device, invalid payload and Flash
  errors use RFC 7807 problem details (diagnostics attached for compile).

## Verification

- `tests/test_simulator.py`: templates (C11 bare-metal content/static
  RobotFile), compiler success/diagnostics (Arduino/C++/MicroPython rejected,
  unlisted BSP calls/heap/missing main, syntax errors, missing template),
  promotion creates device+credential+descriptor, heartbeat/
  telemetry/invalid telemetry, command ack/result lifecycle, Flash success and
  failure/unknown device, inactive catalog rejection.
- `tests/test_migrations.py`: `simulator_devices` table and columns.
- Frontend: `src/simulator/circuit.test.ts` solver/geometry/palette and
  widget-property tests (defaults for every palette item, old-project
  normalization, auto/custom labels, NC pushbutton, invalid resistor warning);
  `src/simulator/circuit.test.ts` also covers curved wire paths through bends,
  midpoint handles, segment insertion/move/remove and wire colour options;
  `src/pages/SimulatorPage.test.tsx` template preload, palette add/drag-drop,
  rotate/wiring/zoom, elastic wire UI (body drag creates bend, handle drag and
  keyboard move/remove, inspector colour/add/remove/straighten, persistence),
  widget inspector editing for LED/resistor/breadboard/
  board/pushbutton/power with persisted properties, compile success/
  diagnostics/template switch, virtual device promotion/heartbeat/telemetry/
  incoming command ack/result, Flash wizard full walk; App route/menu test.
  Backend `tests/test_simulator.py` verifies widget properties survive
  promotion and Flash.
- Totals: **211 Python tests**, **75 frontend tests in 10 files**;
  ruff/ESLint/typecheck/`npm run build` and `VITE_BASE_PATH=/device-manager/`
  build green.
- Live verification fili elastici (commit `3d85fd7`, bundle
  `index-BVJh8NKp.js` / `index-CGavskRm.css`): bundle e CSS contengono
  `Proprietà filo`, `Aggiungi piega`, `Raddrizza filo`, `Colore filo`,
  `Rimuovi piega`, `Trascina il filo`, `sim-wire-bend-handle`,
  `sim-wire-add-handle`, `sim-wire-handle-ring`, `sim-wire-bend-list`;
  `/health` ok; 6 template, 0 virtual device e 2 dispositivi invariati.
- Live verification widget proprietà (commit `559adb6`, bundle
  `index-GPf4GoEl.js` / `index-DCDnmEsU.css`): bundle e CSS contengono
  `Proprietà widget`, `Colore LED`, `Colore capsula`, `Tipo contatto`,
  `Valore resistenza (Ω)`, `Ripristina proprietà`, `Nome widget`,
  `Colore breadboard`, `Colore scheda`, `Resistenza non valida`,
  `sim-inspector`, `sim-swatch-option`, `sim-segmented-button`; `/health` ok;
  6 template simulator, 0 virtual device, 2 dispositivi, 3 hardware e 6
  firmware invariati.
- Previous live verification (commit `5b1aef7`, console bundle `index-UkT00eb5.js` /
  `index-D-h2EwBx.css`): bundle contains `Simulatore di circuiti`, `Flash
  firmware`, `Promuovi a virtual device`, `Template firmware`, `Collega fili`,
  `sim-canvas-surface`, `flash-overlay` and the `Simulatore` menu entry;
  `GET /api/v1/simulator/templates` returns 6 active templates
  (historical mixed C++/MicroPython templates, later migrated to C11
  bare-metal); migration `0008` applied
  (`GET /api/v1/simulator/devices` total 0); 2 existing devices, 3 hardware,
  6 firmware and `/health` remain intact.


## Properties inspector (2026-12-18)

Selecting any widget shows, in the right-hand inspector on desktop, all editable
properties (name, colour, resistance/voltage, contact type, breadboard/board
theme) plus a read-only "Tutte le proprietà" summary: type, id, position X/Y,
dimensions, rotation in degrees, board hardware/template, pin list and
pushbutton pressed state. Selecting a wire shows colour, bends and read-only
from/to endpoints, bend count and id. Values persist in localStorage and in
project payloads.



## Breadboard, ESP8266 pinout and flexible wires (2026-12-18)

- **Breadboard**: every physical hole is a pin. Properties include `rows` (2..10)
  and `columns` (5..63) plus `orientation` and `showLabels`; inspector group
  `Dimensione (R × C)` with Righe/Colonne inputs, presets 10×17 / 10×30 / 10×63,
  derived point summary and grouped `Pin esposti` list. Default 10×30 exposes
  400 unique holes (A1..J30 plus T+/T-/B+/B- rails 1..25); 10×17 = 270 and
  10×63 = 730. The canvas draws all signal holes, rail bands and full pin targets,
  solver connectivity follows column halves/rail strips, resizing with attached
  wires asks confirmation and removes only affected wires on confirm.
- **ESP8266 full 30-pin NodeMCU/LoLin pinout**: 2 rows × 15 unique keys
  (A0, RSV1/2, SD0..SD3, CMD, CLK, GND1..4, 3V3_1..3, EN, RST, VIN, D0..D8,
  RX, TX) with labels/tooltips and GPIO aliases (D4 = GPIO2, etc.). Every pad is
  a wire target; inspector lists `Pin esposti · 30` chips; legacy `3V3`/`GND`
  endpoints map to `3V3_1`/`GND1`; backend accepts Dn, GPIO aliases, numeric
  GPIO and legacy aliases.
- **Flexible wires**: natural cubic Bézier sag without bends; Catmull-Rom smooth
  chain through up to 4 bends snapped to an 8 px grid; selected wire shows green
  endpoint handles (re-plug by dragging near any pin with snap ring), dashed
  `+` add handles at each segment midpoint (drag to create/move a bend), bend
  handles with 8 px/1 px keyboard nudging and Delete removal, double-click add,
  inspector add/remove/straighten/color/delete; component drag updates wire
  curves live; max 4 bends enforced in UI and backend with Italian diagnostics.
- **Tests**: backend validates full breadboard pins, ESP8266 aliases, invalid
  breadboard/board pins, rows/columns bounds and max 4 bends; assistant schema
  and validation accept dynamic breadboard dimensions/pins and reject missing
  holes. Frontend tests cover 400/270/730 DOM pins, presets/persistence, resize
  confirmation removing wires, 30 ESP8266 pads and inspector chips, wire sag,
  segment handles, bend cap/re-plug and live component drag. Totals: **213
  Python tests**, **84 frontend tests in 10 files**; ruff/ESLint/typecheck/build
  and base-path build green.


## Automatic cleanup of legacy localStorage projects (2026-12-18)

The simulator project persists under `device-manager.simulator.project.v1`.
On Simulator load (`SimulatorPage.loadData`):

- A stored project with a non-`c` language (`cpp`, `python`, etc.) is removed
  immediately and replaced by a clean project generated from the active template
  (default circuit, static RobotFile C source, board synced to the active
  hardware). A non-blocking `role="status"` notice explains the automatic
  regeneration; no blocking alert, no **Rigenera dal template ...** button and
  Compila/Playbook/Flash stay enabled.
- Malformed JSON, an invalid project shape or a project whose hardware/firmware
  no longer matches any active template is likewise removed and regenerated from
  the active template with the non-blocking notice.
- A valid stored C project (name, code, circuit, active hardware/firmware,
  optional virtual device) is preserved unchanged apart from normal missing
  virtual-device cleanup and empty-code filling from its matching template.
- Selecting a simulator virtual device with a non-`c` language also regenerates
  from the active template instead of showing a blocking banner.
- This cleanup is frontend-local only: it never calls backend reset/fixture
  endpoints and does not alter catalog, devices or database state. Backend
  fixture resets remain owned by backend migrations/operations.
- Tests in `SimulatorPage.test.tsx`: legacy C++ cleanup with fetch assertions
  that only read templates/devices/assistant status and never call reset/fixture
  endpoints; legacy MicroPython cleanup; malformed JSON and invalid shape
  cleanup; valid stored C project preservation. Suite **94 frontend tests in 10
  files**; lint/typecheck/build/base-path build green.


## Pulsantiera sotto la board, LED comandato dal pulsante, connessione/invio broker e file progetto (2026-12-18)

- **Pulsantiera subito sotto la board**: `SimRunPanel` è renderizzato tramite la
  prop `belowCanvas` di `CircuitCanvas`, dentro `.sim-canvas-column` appena sotto
  `.sim-canvas-surface` e prima del suggerimento canvas. Il testo visibile spiega:
  **RUN** avvia il firmware e rende il circuito interattivo; **STOP** spegne il LED
  e torna alla modifica. Un badge mostra lo stato MQTT (`MQTT non connesso`,
  `MQTT connesso · magicbox.local:8883`, `MQTT in pausa · magicbox.local:8883`).
- **Interazione solo in RUN**: in STOP/pausa il click su un pulsante del circuito
  seleziona il widget per l’ispezione/modifica ma non cambia `pressed` né lo stato
  simulato; in RUN il pulsante commuta lo stato. Anche Enter/Spazio segue la stessa
  regola. Il circuito di esempio collega in serie `3V3 → resistenza → pulsante →
  LED → GND`: a riposo il LED è spento, premendo si accende, ripremendo si spegne;
  STOP/Ripristina riportano `pressed=false` e LED spento.
- **Connessione e messaggio broker**: a RUN la Console seriale mostra la sequenza
  `MQTT: connessione a mqtt broker magicbox.local:8883 (TLS)...` e
  `MQTT: connesso a mqtt broker magicbox.local:8883 (TLS) · client sim-esp8266`,
  coerente con il broker TLS test-lab sulla 8883 (sessione simulata, nessuna
  connessione di rete dal browser). A ogni cambio LED durante RUN la Console mostra
  `Invio messaggio al broker MQTT → topic "magicbox/devices/serra-intelligente/events"`
  e `MQTT PUBLISH → payload: "led value changed: new value=<0|1>"`. In pausa o STOP
  non vengono pubblicati eventi. `broker_config.h` espone host `magicbox.local`,
  porta `8883`, TLS, topic `magicbox/devices/serra-intelligente/events`, formato
  `led value changed: new value=%d` e nessun segreto.
- **Migrazione circuito di prova**: al caricamento un progetto salvato con il vecchio
  circuito (LED diretto su 3V3 e pulsante su D1/GND, quindi LED sempre acceso) viene
  riconosciuto da `migrateLegacyStarterCircuit` e riportato in serie
  `3V3 → resistenza → pulsante → LED → GND`, mantenendo nome, codice, file e
  componente extra; il vecchio `broker_config.h`/`README.md` predefiniti vengono
  aggiornati automaticamente. I circuiti personalizzati restano intatti.
- **Editor multi-file**: tab `main.c`, `robotfile.h`, `broker_config.h`, `bsp.h`
  (sola lettura) e `README.md`. `robotfile.h` contiene la costante statica
  `ROBOTFILE_YAML`; `main.c` include `robotfile.h` e `broker_config.h`; `bsp.h`
  documenta il contratto BSP. Le modifiche sono salvate in `project.files` nel
  localStorage; al Compila/Promuovi/Flash/Playbook/Assistente il sorgente inviato è
  composto inlinando `robotfile.h` e `broker_config.h` in `main.c` (le include
  locali vengono risolte, il backend continua a ricevere un singolo sorgente C11
  valido con RobotFile statico). I file restano bloccati durante la sessione.
- **Test**: 3 nuovi test in `SimulatorPage.test.tsx` (posizione Pulsantiera e tab
  file; gating STOP/pausa, toggle LED e messaggi broker 0/1 con STOP che spegne;
  modifica `broker_config.h` e verifica sorgente composto). Aggiornati i test
  esistenti di layout/editor e circuito di esempio. Suite **97 frontend in 10 file**
  verde; lint/typecheck/build/base-path build puliti.


## Trascinamento solidale della breadboard (2026-12-18)

> **Modello vincolante E-R (2026-12-18):** la regola wire-only precedente è
> superata da [`breadboard-er-model.md`](breadboard-er-model.md). La breadboard
> possiede la collezione completa `holes`; ogni foro ha al più un occupant
> `{componentId, portId}` verso un componente esterno. Il gruppo di spostamento
> è esattamente breadboard + componenti innestati nei suoi fori; i fili restano
> collegamenti elettrici e non aggiungono componenti al gruppo.

- **Collezione fori**: `materializeBreadboardHoles` genera un foro per ogni
  chiave fisica (R x C + 4 binari) con `id`, `area`, `row`/`column` o
  `rail`/`index` e `occupant`. `breadboardHoles`, `holeById`,
  `mountedComponentIds` e `componentMount` espongono il modello; i progetti
  legacy senza `holes` vengono normalizzati con tutti i fori vuoti, mentre
  occupant dangling/duplicati vengono rimossi.
- **Operazioni atomiche**: `seatComponent` valida pin/fori liberi e riferimenti
  e aggiorna i fori solo se tutto è valido; `unseatComponent` rimuove i
  riferimenti di un componente. Al drag di un componente non-breadboard i suoi
  occupant vengono staccati; al rilascio `autoSeatComponent` calcola i fori
  vicini ai pin (tolleranza 10 px), allinea il componente e lo riaggancia se
  i fori sono liberi. Il drag di una breadboard muove solo i componenti
  referenziati dai suoi fori; board, altre breadboard e componenti collegati
  solo via filo restano fermi (i fili si tendono).
- **Persistenza e validazione**: le `holes` viaggiano dentro i componenti
  breadboard in localStorage e nelle API del simulatore; il backend valida
  collezione completa, ID foro noti/univoci, occupant esistenti e montabili, pin
  validi, nessun pin duplicato e nessun componente su due breadboard. Gli
  schemi dell'assistente accettano `holes` opzionali e i progetti senza `holes`
  restano validi.
- **Test**: unit test per materializzazione fori, seat/unseat atomico, mount
  derivato, gruppo solo-innestati (wire-only escluso), migrazione legacy,
  riparazione dangling e resize; test UI per LED innestato senza fili, LED
  libero, LED solo collegato via filo, rilascio sui fori e drag successivo;
  test backend per holes valide, legacy e riferimenti invalidi; test assistente
  per input/proposta con holes. Suite **120 frontend in 11 file** e **219
  Python** verdi; lint/typecheck/build/base-path puliti.

## Resistenza assiale reale con bande colore (2026-12-18)

- Il widget resistenza non usa più il simbolo schematico a zigzag: viene disegnato
  un resistore assiale reale con terminali metallici, corpo cilindrico nocciola
  (`#d8b56f`) con luci/ombre e quattro bande colore verticali.
- Le bande sono calcolate dal valore in ohm tramite `resistorColorBands` (codice
  a 4 bande ±5%: due cifre significative, moltiplicatore, tolleranza oro). Esempi:
  220 Ω → rosso rosso marrone oro; 330 Ω → arancione arancione marrone oro;
  1 kΩ → marrone nero rosso oro; 4,7 kΩ → giallo viola rosso oro.
- `.sim-glyph-resistor` nella palette e nell’ispettore mostra una miniatura del
  resistore con le bande; l’ispettore elenca le bande calcolate con pallini colore
  e l’`aria-label` del widget include valore e nomi delle bande. Le bande si
  aggiornano subito quando si modifica il valore o si sceglie un preset.
- Test: unit test `resistorColorBands` per 220/330/100/1k/4.7k Ω e fallback;
  test UI aggiornato verifica corpo reale (nessun path zigzag), 4 bande colorate,
  cambio a 330 Ω e 1 kΩ, aria-label e riepilogo bande nell’ispettore. Suite
  **101 frontend in 10 file** verde; ESLint/typecheck/build/base-path puliti.


## Collegamento fili diretto senza modalità (2026-12-18)

- Rimossi i pulsanti di modalità `Seleziona` / `Collega fili`: il canvas è
  sempre in modalità progetto e i pin sono sempre bersagli di collegamento.
- **Trascina da un pin all'altro**: pointerdown su un pin (o entro il raggio
  magnetico di un pin di un componente/board) avvia un filo; il filo di anteprima
  tratteggiato segue il puntatore, si aggancia al pin più vicino entro 28 px
  mondo con anello di snap ed etichetta, e il rilascio sul pin crea il filo.
  Rilascio sul vuoto annulla; Esc annulla; uscita dal canvas annulla.
- **Avvicinamento magnetico**: passando vicino a un pin compare un anello di
  focus blu e il cursore crosshair; i pin di breadboard hanno area di hit
  dedicata (6,5 px mondo) per non rubarsi i fori adiacenti, board 10 px,
  componenti 16 px. Su componenti e board il pointerdown entro 16 px dal proprio
  pin avvia il filo invece di spostare il componente (il corpo centrale continua
  a trascinare il componente; per la breadboard resta il drag dal corpo/foro).
- **Clic su due pin** resta supportato: primo clic arma il pin (anello ambra),
  muovendo il puntatore il filo si aggancia al pin vicino, secondo clic completa;
  stesso pin annulla. Il filo creato viene selezionato e apre l'ispettore.
- I pin ora sono sempre disegnati come fori/pad fisici (niente overlay da
  modalità); il trascinamento di un componente o breadboard, le pieghe dei fili
  e il ricollocamento degli estremi restano invariati.
- Test: rimossi i clic sulle vecchie modalità dai test esistenti; aggiunti test
  UI per assenza dei pulsanti modalità, hover magnetico, clic-clic, drag
  pin→pin con anteprima/snap/creazione, avvio del filo premendo vicino a un pin.
  Suite **103 frontend in 10 file** verde; ESLint/typecheck/build/base-path/ruff
  puliti.


## Circuito di esempio riordinato e ripristino automatico (2026-12-18)

- **Layout compatto e leggibile**: la board ESP8266 resta a sinistra (32,112),
  la breadboard 10 × 30 è sotto la riga dei componenti (336,300), e resistenza
  (344,124), pulsante (496,100) e LED (632,92) sono allineati in alto in ordine
  di serie senza sovrapposizioni. I fili non attraversano più board e breadboard
  in diagonale:
  1. `3V3_2` (lato destro board) → resistenza `p1` (rosso);
  2. resistenza `p2` → pulsante `p1` (giallo);
  3. pulsante `p2` → LED `a` (blu);
  4. LED `k` → binario negativo breadboard `T-15` (verde);
  5. binario `T-1` → board `GND3` (verde).
- **Pin di alimentazione equivalenti**: nel solver i pin ripetuti della board
  (`3V3_1..3V3_3` e `GND1..GND4` per ESP8266) sono uniti nella stessa rete
  elettrica, così il circuito funziona usando i pin del lato destro vicini ai
  componenti e la breadboard. A riposo il LED è spento, premendo il pulsante si
  accende, con STOP/Ripristina torna spento.
- **Fili visibili sopra breadboard e componenti**: i fili ora sono disegnati dopo
  i widget e prima dei pin, quindi i collegamenti ai fori della breadboard non
  spariscono più sotto il corpo della board.
- **Ripristino automatico del vecchio esempio**: al caricamento, i progetti
  salvati con il vecchio circuito (sia quello sempre acceso sia quello serie
  precedente, con le vecchie posizioni sparse) vengono riconosciuti da
  `migrateLegacyStarterCircuit` e riportati al nuovo layout pulito, mantenendo
  componenti extra, proprietà personalizzate, file progetto e progetto salvato.
  I circuiti personalizzati con componenti spostati non vengono toccati;
  `Carica esempio` ricarica comunque il circuito pulito.
- **Test**: nuovo test di layout (posizioni, nessuna sovrapposizione, 5 fili
  ordinati), test di migrazione dal vecchio layout serie con componente extra e
  verifica che un circuito personalizzato spostato resti intatto; aggiornato il
  test inspector per la nuova posizione LED (632,92). Suite **105 frontend in 10
  file** e **214 Python** verdi; ESLint/typecheck/build/base-path/ruff/format
  puliti.

## README del progetto in italiano (2026-12-19)

- `readmeForProject` e `FILE_DESCRIPTIONS` usano prosa italiana: niente
  “startup/superloop/bare-metal/host/topic/payload/watchdog”; restano solo nomi
  di file, identificatori di codice, sigle tecniche e etichette UI (`RUN`/`STOP`).
- Il vecchio README generato automaticamente (marcatori legacy) viene
  sostituito al caricamento con quello italiano aggiornato; un README modificato
  dall’utente viene conservato. Test in `frontend/src/simulator/files.test.ts`.
- Suite **120 frontend in 11 file** e **219 Python** verdi.

## Virtual device in anagrafica e creazione dal simulatore (2026-12-19)

- **Anagrafica**: `devices.is_virtual` (booleano, default `false`, immutabile)
  con migrazione `0012_device_is_virtual` (backfill dei soli dispositivi in
  `simulator_devices`, indice, downgrade pulito). Lista e dettaglio dispositivo
  espongono `is_virtual`, `firmware_code` (risolto dal catalogo) e, nel
  dettaglio, `simulator_device_id`.
- **API dispositivi**: filtro `is_virtual=true|false` (accetta anche `1`/`0`,
  errore `invalid_query` per valori invalidi), combinabile con gli altri filtri;
  `PATCH /api/v1/devices/{id}` rifiuta `is_virtual`.
- **Creazione virtual device**: rimosso il dropdown `Virtual device del
  progetto`. Il pannello mostra un modulo con Nome dispositivo, Codice
  dispositivo (suggerimento modificabile `sim-<12 hex>`), Hardware, Firmware,
  Codice firmware in sola lettura e Tipo `Virtuale`; `Crea dispositivo
  virtuale` invia `hardware_uid` e registra il dispositivo. Dopo la creazione il
  pannello mostra il riepilogo completo (Nome, Codice dispositivo, Tipo,
  Hardware, Firmware, Codice firmware, Stato, Firmware flash), il link `Apri in
  Dispositivi` e `Sgancia dal progetto`; un cambio template su un progetto
  collegato lo sgancia chiedendo di creare un nuovo dispositivo.
- **Promozione atomica**: `promote_device` crea in un'unica transazione
  dispositivo (`is_virtual=true`), descriptor, credenziale, stato, messaggio di
  enrollment e riga `simulator_devices`; codice duplicato → 409
  `device_code_conflict`, formato invalido → 422 `invalid_device_code`,
  qualsiasi errore rollback completo. Il codice omesso/vuoto genera ancora
  `sim-<12 hex>`.
- **Dispositivi**: badge `Reale`/`Virtuale`, chip `Codice dispositivo`, firmware
  con `Codice firmware`, filtro `Tipo` (Tutti/Reali/Virtuali); il dettaglio
  mostra Tipo, Codice dispositivo, Hardware, Firmware + Codice firmware e il
  link `Apri nel simulatore` (`/simulator?virtual=<simulator_device_id>`).
- **FlashWizard**: nessun dropdown globale dei virtual device; usa il
  dispositivo collegato al progetto oppure lo stesso modulo di creazione del
  pannello. Il simulatore carica il progetto da `/simulator?virtual=...`.
- **Test**: 128 frontend in 11 file e 223 Python verdi; lint, typecheck, build e
  build con `VITE_BASE_PATH=/device-manager/` puliti. Verifica live del bundle,
  migrazione applicata, API e pagina Dispositivi.

## Editor RobotFile YAML con Esporta/Importa (2026-12-19)

Il tab `robotfile.h` non mostra più il textarea C generico: apre un editor YAML
strutturato mantenendo invariato il contratto del firmware (letterale statico
`static const char ROBOTFILE_YAML[]` in `robotfile.h`).

- **Estrazione e round-trip C↔YAML**: `frontend/src/simulator/robotfileYaml.ts`
  estrae il letterale statico C (gestione escape `\"`, `\\`, `\n`, `\r`, `\t`,
  concatenazione di stringhe adiacenti), lo formatta in YAML leggibile con
  ordine schema e rigenera il file C con escape corretto. L'apertura del
  progetto mostra YAML formattato 2 spazi, una chiave/lista per riga; il file C
  non cambia finché l'utente non modifica.
- **Validazione schema RobotFile v1**: parser/validatore TypeScript allineato
  al backend (`robotfile`, `name`, `hardware`, `firmware_version`,
  `heartbeat_interval_s`, `channels`, `commands`; canali uplink, campi e
  parametri tipizzati, enum, limiti, SemVer, slug, duplicati, campi
  sconosciuti, JSON rifiutato, limite 64 KiB, niente tabulazioni, indentazione
  a multipli di 2 spazi). Errori italiani con riga e colonna; la barra errore
  indica che `robotfile.h` resta all’ultima versione valida.
- **Editing**: `RobotFileYamlEditor.tsx` con gutter numeri di riga, syntax
  highlight scuro, scroll sincronizzato, `Tab` inserisce 2 spazi, `Ctrl/Cmd+S`
  salva, `Esc` esce dall’editor, footer `YAML v1 · indentazione 2 spazi · ... ·
  max 64 KiB` e conteggio righe/byte; anteprima richiudibile
  `Codice C generato in robotfile.h (static const char ROBOTFILE_YAML[])`.
- **Modifiche valide/invalide**: ogni testo valido riscrive
  `files['robotfile.h']` con il letterale C rigenerato e aggiorna
  `project.code` (compilazione, RUN, Flash, Playbook, assistente e promozione
  usano il sorgente aggiornato). Testo invalido lascia `robotfile.h` e
  `project.code` all’ultima versione valida, conserva il buffer nella scheda e
  blocca Compile, RUN e creazione del virtual device portando il focus
  sull’errore; cambiando scheda il buffer resta.
- **Toolbar**: stato `YAML valido`/`YAML non valido` (`role=status`),
  `Formatta` (normalizza tab/spazi/CRLF/indentazione/newline finale),
  `Esporta` (scarica `robotfile.yaml`, `text/yaml;charset=utf-8`, anche se il
  buffer è invalido, con toast e nessuna chiamata di rete), `Importa` (file
  `.yaml/.yml`/MIME YAML, max 64 KiB, UTF-8: solo se valido sostituisce buffer
  e rigenera C con toast; invalido/oversize lascia intatto il contenuto e
  mostra errore con riga/colonna; stesso file reimportabile).
- **Compatibilità dati**: `normalizeProjectFiles` migra un eventuale
  `robotfile.h` legacy non valido quando il codice C contiene già una
  dichiarazione `ROBOTFILE_YAML` valida; i RobotFile validi personalizzati
  restano invariati.
- **Test**: 142 test frontend in 12 file e 223 Python verdi; lint, typecheck,
  build e build con `VITE_BASE_PATH=/device-manager/` puliti. Nuovi test:
  `robotfileYaml.test.ts` (estrazione/serializzazione/escape, schema,
  formattazione, errori, 64 KiB) e integrazione `SimulatorPage.test.tsx`
  (apertura YAML, modifica valida → C/compilazione, modifica invalida →
  blocco/focus/rollback, Formatta/Esporta/Importa valido-invalido-oversize,
  cambio scheda e Tab/Ctrl+S).

## Componenti dello starter innestati nella breadboard (2026-12-19)

Feedback owner seq5473: resistenza, pulsante e LED dello starter erano disegnati
sopra la breadboard senza occupare alcun foro. Ora il circuito di esempio li
monta fisicamente sulla basetta.

- **Starter montato**: breadboard 10 × 30 a (336, 300); resistenza in `C4`/`C11`
  a (415, 366), pulsante in `C14`/`C17` a (545, 320), LED in `C20`/`C22` a
  (635, 300). I pin cadono esattamente sui fori occupati (la spaziatura dei pin
  di resistenza, pulsante, LED e alimentazione è allineata al passo 15 px delle
  colonne: 105, 45, 30, 45 px) e i corpi sono contenuti nella breadboard senza
  sovrapposizioni. I 5 fili del serie restano quelli del layout compatto
  (`3V3_2 → resistenza p1`, `p2 → pulsante p1`, `p2 → LED a`, `LED k → T-15`,
  `T-1 → GND3`).
- **Migrazione automatica**: `migrateLegacyStarterCircuit` riconosce anche il
  precedente starter compatto con componenti flottanti (posizioni 344,124 /
  496,100 / 632,92 e stessi 5 fili), lo riposiziona e lo innesta; continua a
  migrare i layout serie precedenti e quello sempre acceso, preservando
  componenti extra, proprietà e progetti spostati personalizzati. Lo starter
  già montato è idempotente (anche se l’utente sgancia un componente).
- **Innesto da palette e trascinamento**: il drop di un componente dalla palette
  sulla breadboard chiama `autoSeatComponent` e lo innesta se i fori sono
  liberi; il drag individuale continua a staccare durante il movimento e
  riagganciare al rilascio. La rotazione di un componente innestato lo sgancia
  per mantenere coerenti pin e fori.
- **Solver**: i pin dei componenti innestati sono uniti elettricamente al foro
  occupato, quindi collegare un filo a un foro della breadboard o a un pin
  innestato nella stessa striscia equivale fisicamente; `simulateCircuit`
  continua a dare LED spento a riposo e acceso premendo il pulsante.
- **Inspector**: per i componenti montabili mostra `Montaggio` con
  `Innestato su breadboard · fori ...` oppure `Non innestato sulla breadboard`
  e il pulsante `Sgancia dalla breadboard`; il componente SVG espone
  `data-seated="true"` quando è innestato.
- **Test**: 147 frontend in 12 file e 223 Python verdi; lint, typecheck, build e
  build con `VITE_BASE_PATH=/device-manager/` puliti. Nuovi test per starter
  montato e pin allineati ai fori, migrazione del vecchio starter compatto,
  idempotenza/preservazione personalizzazioni, auto-seat al drop, inspector con
  stato e sgancio, ripristino con `Carica esempio` e migrazione automatica del
  progetto salvato.

## Import/export progetto per VS Code e Flash secondario (2026-12-19)

Feedback owner seq5859 (screenshot: pulsante `Flash` blu primario evidenziato):
- **Flash secondario**: il pulsante `Flash` nella barra superiore del simulatore
  usa ora `className="secondary"` (bianco/neutro come `Carica esempio`,
  `Compila`, `Playbook`, `Esporta progetto`, `Importa progetto`), con tooltip
  `Flash virtuale: installa il firmware sul dispositivo virtuale`; resta
  disabilitato senza firmware/template. L’unico pulsante primario della zona
  simulazione resta `RUN` nella pulsantiera. Nessun cambio di comportamento al
  wizard di Flash virtuale.
- **Esporta progetto (aggiornato 2026-12-20, ADR-0012)**: il pulsante invia i
  file del progetto, il RobotFile YAML e il circuito a
  `POST /api/v1/simulator/project-package` e scarica `progetto-<slug>.zip`: lo
  stesso pacchetto di **Scarica Boilerplate** (stessa struttura, harness
  `AGENTS.md`/`.docs`/`.agents`, `Makefile`, `.vscode`, `src/`, `include/`).
  Feedback `Progetto esportato: <filename> · stesso pacchetto del Boilerplate
  firmware · apri la cartella in VS Code ed esegui make flash`. L’import legge
  il nuovo layout e accetta ancora i vecchi ZIP piatti. La descrizione seguente
  del vecchio ZIP piatto resta come storico.
- **Esporta progetto**: nuovo pulsante secondario `Esporta progetto` (disabilitato
  durante RUN/import) che genera e scarica `progetto-<slug>.zip` con:
  - `project.json`: `format: device-manager-simulator-project`, `version: 1`,
    nome, hardware, versione firmware, `language: "c"`, `virtualDeviceId`,
    `components`, `wires` e copia dei file;
  - `main.c`, `robotfile.h`, `broker_config.h`, `bsp.h`, `README.md` (stessi file
    del progetto simulatore, con `bsp.h` di sola lettura);
  - `robotfile.yaml`: RobotFile YAML leggibile/modificabile in VS Code.
  ZIP non compresso (metodo store) scritto lato browser senza dipendenze,
  timestamp DOS fisso e flag UTF-8; feedback `Progetto esportato: <filename> · 7
  file · apri in VS Code`. Blocco con errore italiano se il RobotFile YAML
  corrente non è valido. Il README generato documenta il flusso VS Code.
- **Importa progetto**: nuovo pulsante secondario `Importa progetto` + input file
  `Scegli file progetto da importare` (`accept=".zip,.json,application/zip,application/json"`),
  disabilitato durante RUN/import. Accetta:
  - ZIP esportato dal simulatore (anche ricompresso deflate o con una cartella
    radice, es. ri-zippato dopo estrazione), con o senza `project.json`;
  - `project.json` / snapshot progetto JSON.
  Lettura ZIP in memoria (limite 2 MB archivio, 1 MB/file, 4 MB decompressi, 200
  voci, UTF-8 obbligatorio, controllo CRC e dimensione, rifiuto percorsi `..`/
    assoluti/cifrati); supporto metodo store e deflate-raw via
  `DecompressionStream`, errore italiano se il browser non lo supporta.
  - Se `robotfile.yaml` è stato modificato nel ZIP viene validato con lo stesso
    schema RobotFile v1 e rigenera `robotfile.h`; altrimenti viene validato
    `robotfile.h`. `main.c` e `robotfile.h` obbligatori; gli altri file mancanti
    vengono normalizzati (README/broker config non legacy preservati, `bsp.h`
    canonical). Circuito normalizzato, board sincronizzata con l’hardware,
    template hardware/firmware verificato tra quelli attivi, `virtualDeviceId`
    mantenuto solo se il virtual device esiste ancora.
  - Applicazione atomica: in caso di file non valido/formato/oversize/template
    mancante viene mostrato `Import progetto non riuscito: ...` in un banner
    `role="alert"` e il progetto corrente non viene toccato. Successo:
    `Progetto importato: <file> · 5 file firmware aggiornati.`, `yamlText`/`yamlError`
    risincronizzati, `activeFile` torna a `main.c`, compile/errori puliti, progetto
    salvato in localStorage.
- **Test**: nuovo `projectBundle.test.ts` (round-trip ZIP completo, filename slug,
  file modificati, `robotfile.yaml` → `robotfile.h`, JSON raw, formati/header
  invalidi, ZIP deflate reale); test SimulatorPage per Flash secondario/tooltip,
  export ZIP (`progetto-progetto-simulatore.zip`, 7 file, toast), import ZIP con
  `main.c` e `README.md` modificati, persistenza localStorage e import invalido
  che preserva il progetto. Suite **161 frontend in 15 file** e **229 Python**
  verdi; Ruff/ESLint/typecheck/build/base-path puliti.
- **Verifica live (commit `b1fa2b6`, bundle `index-CMLgn9jo.js` 545.630 byte,
  CSS `index-BsoQutlM.css`, `/health` 200)**: il bundle live contiene `Esporta
  progetto`, `Importa progetto`, `Scegli file progetto da importare`, tooltip
  `Flash virtuale: installa il firmware sul dispositivo virtuale`, formato
  `device-manager-simulator-project`, prefisso `progetto-` e il README aggiornato
  `Esporta e importa il progetto`. Test DOM completi su ZIP store/deflate,
  round-trip, modifica file, rigenerazione da YAML, errori atomici, export/import
  UI e classe `secondary` del pulsante Flash. Non eseguita misurazione visiva in
  browser reale su `magicbox.local` (certificato locale rifiutato dal browser).
