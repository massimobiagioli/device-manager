# Simulator compatibility and static RobotFile in MicroPython projects

Date: 2026-12-18
Owner: Rep (Lead Dev), implementing the owner request (`il circuito deve
essere compatibile con hardware/firmware ed il robotfile deve essere definito
in maniera statica dentro il progetto micropython`) and the binding design
specification.

## Rules now enforced

1. **MicroPython only.** Every simulator template is a MicroPython project
   (`language: "python"` in the API, shown as **MicroPython** in the UI). The
   virtual C++ compiler branch and C++ templates were removed. Requests for
   `cpp` (or any other language) fail with a clear blocking message; old
   stored browser projects and legacy virtual devices are blocked in the UI
   with an Italian banner and a **Rigenera dal template MicroPython** action.
2. **Static RobotFile inside the project source.** The project must define
   exactly one top-level literal constant:
   ```python
   ROBOTFILE_YAML = """
   robotfile: "1"
   ...
   """
   ```
   `app/simulator/robotfile.py` extracts it with Python `ast` (never `exec` or
   runtime evaluation) and validates it with the same YAML v1 RobotFile parser
   used by devices. Missing, dynamic (f-string, concatenation, call,
   variable), nested (inside function/class/conditional), duplicated, JSON,
   invalid or oversized descriptors are rejected with diagnostics. The
   extracted literal string is the single source of truth: templates expose
   its name, promotion enrolls it, and Flash verifies it against the device's
   active descriptor hash.
3. **Catalog compatibility.** Hardware and firmware must exist, be active and
   belong together via the active catalog template lookup. The static RobotFile
   `hardware` and `firmware_version` must exactly match the project selection.
4. **Circuit compatibility.** The circuit must contain exactly one `board`
   widget; its `hardware` must equal the project selection. Every wire endpoint
   must reference an existing component and valid port; board pins are checked
   against the board pinout (`app/simulator/boards.py`, kept in sync with the
   UI's logical pins: `3V3`, `GND`, `D1`, `D2`, `A0` plus board-specific
   aliases such as ESP8266 D0..D8, ESP32-C3 D0..D10, Pico GP0..GP28).
   Firmware `Pin(...)` calls with constant pins are also checked against the
   board pinout; dynamic pin expressions are rejected as unverifiable.
5. **Descriptor/firmware coherence.** Every channel and command declared in the
   static RobotFile must be referenced by the MicroPython firmware (string
   literal such as `TELEMETRY_CHANNEL = "telemetry"`,
   `COMMAND_SET_RELAY = "set_relay"`). Templates include these references.
6. **Server-side enforcement everywhere.** Compile (now requires the circuit
   payload), promotion, Flash and the AI assistant proposal endpoint share
   `validate_project_compatibility`; assistant PydanticAI output validation
   uses the same rules with `ModelRetry`. Promotion/Flash failures return
   Italian messages and create no virtual device on failure.

## Backend changes

- `app/simulator/boards.py`: component ports, logical board pins, per-board
  pin aliases, pin existence helper, template PIN choices.
- `app/simulator/robotfile.py`: AST static `ROBOTFILE_YAML` extractor.
- `app/simulator/compatibility.py`: hardware/firmware/RobotFile/circuit/pin/
  coherence validation shared by simulator and assistant.
- `app/simulator/templates.py`: all templates are MicroPython projects with
  the static RobotFile literal embedded at the top, channel/command constants
  and board-appropriate `machine.Pin` setup.
- `app/simulator/compiler.py`: only Python/MicroPython syntax validation
  remains; unsupported languages return a blocking diagnostic.
- `app/simulator/service.py`: compile accepts optional circuit (API requires it
  for validation), promotion enrolls the extracted static YAML, Flash
  re-extracts and rejects a changed descriptor with `robotfile_mismatch`.
- `app/api/schemas.py` / `app/api/simulator.py`: compile request accepts and
  forwards `circuit`.
- `app/assistant/{schemas,validation,service}.py`: MicroPython-only schema and
  prompt; static RobotFile and full compatibility validation in the PydanticAI
  output validator and final endpoint check.
- Frontend: `SimulatorLanguage` is MicroPython-only; compile sends the circuit;
  template/editor/assistant/Flash labels say MicroPython; legacy C++ projects
  are blocked with a clear Italian banner and template regeneration button;
  editor panel explains the static `ROBOTFILE_YAML` contract.

## Verification

- Backend `tests/test_simulator.py` (5 tests): all templates MicroPython with
  parseable static RobotFile; compile success; C++ blocked; missing/dynamic/
  nested/duplicated/JSON/invalid/mismatched RobotFile blocked; wrong/missing
  board, bad wire pin, bad firmware pin, unreferenced channel/command blocked;
  promotion uses the extracted static YAML hash; Flash revalidates and rejects
  a changed descriptor; ESP32_C3 and RPI_PICO templates compile and promote;
  compile without circuit blocked; inactive catalog blocked.
- Backend `tests/test_assistant.py` (7 tests): proposal validation rejects
  missing/dynamic RobotFile, descriptor mismatch, missing channel reference and
  invalid firmware pin; output validator retries/model correction; real
  DeepSeek local run (below).
- Frontend `SimulatorPage.test.tsx` (10 tests) / total **72 frontend tests in
  10 files**: legacy C++ project blocked + regenerate; compile sends circuit and
  MicroPython; template switch; assistant/Flash flows. ESLint, typecheck, build
  and `VITE_BASE_PATH=/device-manager/` build green.
- Backend total **208 Python tests**; ruff check/format green.
- Real local DeepSeek check (no secret printed): prompt asking for red LED on
  D1 with 220 Ω and MicroPython firmware returned a valid MicroPython project
  with static `ROBOTFILE_YAML`, board/resistor/LED circuit, compile success
  (1559 bytes) and full compatibility valid.
- Live verification (commit `dd833d0`, bundle `index-BGWBq2PK.js` /
  `index-CNd7xoWc.css`): all 6 live templates (ESP32_C3/ESP8266/RPI_PICO ×
  1.0.0/1.1.0) are `python` with static `ROBOTFILE_YAML` and runnable
  descriptor names; live compile ESP8266 1.0.0 with valid circuit succeeds
  (1463 bytes); missing RobotFile, `cpp`, invalid wire pin `D99` and missing
  circuit are blocked with Italian diagnostics; live promotion with wrong
  board returns 422 `compile_failed` and simulator/devices count remains 0;
  bundle/CSS contain MicroPython labels, static RobotFile note, legacy
  regeneration banner/action and no old C++ UI strings; `/health` ok.
