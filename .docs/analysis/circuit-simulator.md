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
  template (catalog hardware/firmware version) preloads its source code and
  language (C++/Arduino for ESP8266 and ESP32_C3, MicroPython for RPI_PICO) and
  synchronizes the board label on the canvas.
- Circuit workspace:
  - Palette (drag & drop onto canvas, or click to add): Breadboard, hardware
    boards from active catalog templates (ESP8266, RPI_PICO, ESP32_C3), LED,
    Resistenza, Pulsante, Alimentazione.
  - Select/move components by dragging, rotate 90° (toolbar or `R`), delete
    component/wire (toolbar or Delete/Backspace), pan canvas by dragging the
    background, zoom with buttons/wheel/reset (50%–200%).
  - Wiring mode: click two ports to create a wire; Esc cancels; wires are
    selectable/deletable and colored.
  - Solver: graph continuity over wires, breadboard strips (A row/B row),
    resistor/button internals; detects short circuit, LED lit with series
    resistor, LED without resistor warning, open/unpowered circuit; pushbutton
    is clickable to open/close its contact.
  - `Carica esempio` restores a starter circuit with board, breadboard,
    resistor, LED and pushbutton wired so the LED is lit.
- Firmware editor: line-numbered dark editor with Tab support and Ctrl+Enter
  compile; diagnostics listed with line/column; `Compila` button calls the
  backend compiler. Compiler result shows artifact id, size and checksum and
  is clearly marked as virtual compiler (test-lab).
- Virtual device panel:
  - `Promuovi a virtual device` registers the circuit as a real registry
    device (hardware/firmware template RobotFile with `telemetry` channel and
    `set_relay` / `read_sensor` commands) with an internal credential hash and
    an initial trusted heartbeat making it online.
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
- `app/simulator/templates.py`: builds deterministic RobotFile YAML per active
  catalog hardware/firmware and language templates.
- `app/simulator/compiler.py`: virtual compiler (`device-manager-simc-1`):
  C++ delimiter/string/comment scan + required `void setup()` / `void loop()`;
  Python `ast.parse`; diagnostics with line/column; checksum/size/artifact id.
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

- `tests/test_simulator.py`: templates (language/template content), compiler
  success/diagnostics (C++ missing brace/functions, Python syntax, missing
  template), promotion creates device+credential+descriptor, heartbeat/
  telemetry/invalid telemetry, command ack/result lifecycle, Flash success and
  failure/unknown device, inactive catalog rejection.
- `tests/test_migrations.py`: `simulator_devices` table and columns.
- Frontend: `src/simulator/circuit.test.ts` solver/geometry/palette tests;
  `src/pages/SimulatorPage.test.tsx` template preload, palette add/drag-drop,
  rotate/wiring/zoom, compile success/diagnostics/template switch, virtual
  device promotion/heartbeat/telemetry/incoming command ack/result, Flash
  wizard full walk; App route/menu test.
- Totals: **192 Python tests**, **58 frontend tests in 10 files**;
  ruff/ESLint/typecheck/`npm run build` and `VITE_BASE_PATH=/device-manager/`
  build green.
- Live verification (commit `5b1aef7`, console bundle `index-UkT00eb5.js` /
  `index-D-h2EwBx.css`): bundle contains `Simulatore di circuiti`, `Flash
  firmware`, `Promuovi a virtual device`, `Template firmware`, `Collega fili`,
  `sim-canvas-surface`, `flash-overlay` and the `Simulatore` menu entry;
  `GET /api/v1/simulator/templates` returns 6 active templates
  (ESP32_C3/ESP8266 C++, RPI_PICO MicroPython, versions 1.0.0/1.1.0); live
  compile of the ESP8266 1.0.0 template succeeds (`simfw-esp8266-1.0.0-...`,
  501 bytes, `simulated: true`) and broken C++ returns success false with
  diagnostic `(1, 14, Parentesi \`{\` non chiusa)`; migration `0008` applied
  (`GET /api/v1/simulator/devices` total 0); 2 existing devices, 3 hardware,
  6 firmware and `/health` remain intact.
