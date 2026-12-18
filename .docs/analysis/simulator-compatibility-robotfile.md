# Simulator compatibility and static RobotFile in C11 bare-metal projects

Date: 2026-12-18
Owner: Rep (Lead Dev), implementing the owner direction **all firmware in C**
(no Arduino/C++, no MicroPython) and Krol's binding C bare-metal specification
(seq3553/seq3566).

## Rules now enforced

1. **C11 bare-metal only.** Every simulator template is a C11 bare-metal project
   (`language: "c"` in the API, shown as **C11 bare-metal** in the UI). Arduino,
   C++ and MicroPython are rejected with Italian diagnostics including line and
   column. Stored browser projects in the simulator localStorage key
   `device-manager.simulator.project.v1` that use a legacy language (`cpp`,
   `python`, etc.), malformed JSON or an invalid/stale shape are removed
   automatically on load and regenerated from the active C template without a
   blocking banner; a non-blocking status notice explains the automatic reset.
   Legacy virtual-device selection also regenerates from the active template;
   backend compatibility checks remain authoritative.
2. **Bare-metal structure.** The firmware owns its lifecycle: includes only C
   standard headers (`stdint.h`, `stddef.h`, `stdbool.h`, `string.h`, `stdio.h`,
   `limits.h`, `stdarg.h`) and `"bsp.h"`; defines `int main(void)` with BSP init
   and a superloop (`for (;;)`/`while`) or ISR; uses static allocation (no
   `malloc`/`free`), `stdint.h` types and `volatile` where needed; calls only
   the documented minimal BSP API (`bsp_init`, `bsp_gpio_*`, `bsp_timer_*`,
   `bsp_watchdog_kick`, `bsp_uart_write`, `bsp_transport_*`, `bsp_telemetry_send`)
   plus helper functions defined in the same source and safe libc helpers
   (`memset`, `memcpy`, `memmove`, `memcmp`, `strlen`, `strcmp`, `strncmp`,
   `strncpy`, `snprintf`, `vsnprintf`, `strtol`, `strtoul`). Unsafe calls
   (`printf`, `sprintf`, `strcpy`, `gets`, `system`, heap) and invented BSP
   functions are rejected.
3. **BSP/hardware boundary (honest scope).** The application, startup logic,
   superloop/ISR, GPIO logic and static RobotFile are bare-metal C. On
   ESP8266/ESP32-C3 the Wi-Fi/TLS stack remains vendor/ROM code; on Pico W the
   CYW43 radio requires its dedicated driver. `bsp.h` wraps only the minimal
   GPIO/timer/UART/Device Manager transport needed by the simulator; virtual
   runtime/BSP maps GPIO/timer/UART onto the circuit. No cross compiler or real
   `.bin`/`.uf2` is produced in this increment: Flash stays virtual until Gate P
   and a pinned toolchain decision.
4. **Static RobotFile inside the C source.** The project must define exactly one
   top-level constant:
   ```c
   static const char ROBOTFILE_YAML[] = "robotfile: \"1\"\n...";
   ```
   `app/simulator/robotfile.py` extracts the decoded C string literal and
   validates it with the same YAML v1 parser used by devices. Missing, dynamic
   (macro/variable/call), pointer, non-`static`/non-`const`, nested (inside a
   function or block), duplicated, JSON, invalid or mismatched descriptors are
   rejected with line/column Italian diagnostics. The extracted string is the
   single source of truth: templates expose its name, promotion enrolls it and
   Flash verifies it against the device active descriptor hash.
5. **Catalog compatibility.** Hardware and firmware must exist, be active and
   belong together via the active catalog template lookup. The static RobotFile
   `hardware` and `firmware_version` must exactly match the project selection.
6. **Circuit compatibility.** The circuit must contain exactly one `board`
   widget whose `hardware` equals the project selection. Every wire endpoint
   must reference an existing component and valid port; board pins are checked
   against the board pinout (`app/simulator/boards.py`, kept in sync with the UI
   logical pins: `3V3`, `GND`, `D1`, `D2`, `A0` plus board-specific aliases such
   as ESP8266 D0..D8, ESP32-C3 D0..D10, Pico GP0..GP28). Firmware pins passed to
   `bsp_gpio_init/write/read/toggle` must be numeric literals, pin strings or
   `#define` numeric constants existing on the board pinout; dynamic pin
   expressions are rejected as unverifiable.
7. **Descriptor/firmware coherence.** Every channel and command declared in the
   static RobotFile must be referenced by the C firmware (C string constants
   such as `TELEMETRY_CHANNEL[] = "telemetry"` and
   `COMMAND_SET_RELAY[] = "set_relay"`). Templates include these references.
8. **Server-side enforcement everywhere.** Compile (requires the circuit
   payload), promotion, Flash and the AI assistant proposal endpoint share
   `validate_project_compatibility`; assistant PydanticAI output validation
   uses the same rules with `ModelRetry`. Promotion/Flash failures return
   Italian messages and create no virtual device on failure.

## Backend changes

- `app/simulator/c_source.py`: deterministic C11 lexer/subset checker: rejects
  MicroPython syntax (`def`, `import`, `from ... import`, `Pin(...)`, triple
  quotes, `print(...)`), Arduino (`Arduino.h`, `setup/loop`, `pinMode`,
  `digitalWrite/Read`, `analog*`, `delay/millis`, `Serial`, `String`) and C++
  (`class`, `namespace`, `template`, `new/delete`, exceptions, `using`, `::`,
  `std::`, etc.); validates headers, balanced delimiters, `int main(void)` +
  superloop/ISR, BSP/call whitelist, no heap/unsafe calls; resolves `#define`
  pin constants and string literals.
- `app/simulator/templates.py`: every active catalog hardware/firmware template
  is a C11 bare-metal project (`#include "bsp.h"`, `static const char
  ROBOTFILE_YAML[] = "..."`, channel/command constants, `bsp_gpio_init/write/
  read`, timer telemetry loop, watchdog kick, `int main(void)` superloop) with
  board-appropriate pin macros from `boards.py`.
- `app/simulator/robotfile.py`: lexer-based extractor for the single top-level
  `static const char ROBOTFILE_YAML[] = "...";` literal.
- `app/simulator/compatibility.py`: hardware/firmware/C RobotFile/circuit/pin/
  coherence validation shared by simulator, Playbook and assistant.
- `app/simulator/compiler.py`: language set is `{"c"}`; any other language is
  rejected with the C11 bare-metal requirement; virtual compiler reports
  line/column diagnostics and stable checksum/size/artifact id.
- `app/simulator/service.py`: compile forwards circuit; promotion enrolls the
  extracted static YAML; Flash re-extracts and rejects a changed descriptor with
  `robotfile_mismatch`; language errors state C11 bare-metal.
- `app/assistant/{schemas,validation,service}.py`: schema `language` is
  `Literal["c"]`; system prompt frames the agent as electronics/IoT/C11
  bare-metal expert, forbids Arduino/C++/MicroPython, documents the BSP API and
  conversion rules; static RobotFile and compatibility validation enforced in
  the PydanticAI output validator and final endpoint check.
- Frontend: `SimulatorLanguage` is `'c'`; template/editor/assistant/Flash labels
  say **C bare-metal**; legacy C++/MicroPython localStorage projects, malformed
  JSON and invalid/stale projects are automatically removed on load and
  regenerated from the active C template with a non-blocking status notice, so
  Compila/Playbook/Flash are never blocked; valid C projects are preserved and
  backend fixture reset is never simulated in the UI; editor panel explains the
  static `static const char ROBOTFILE_YAML[]` contract.

## Verification

- Backend `tests/test_simulator.py` (6 tests): all templates C bare-metal with
  parseable static RobotFile and compile success on every active/created
  hardware; Arduino headers/APIs, C++ constructs/language, MicroPython
  language/source, invented BSP calls, dynamic memory and missing `main`
  rejected with Italian line/column diagnostics; missing/dynamic/non-static/
  nested/duplicated/JSON/invalid/mismatched RobotFile blocked; wrong/missing
  board, bad wire pin, bad firmware pin, unreferenced channel/command blocked;
  C project passes promotion/ingest/commands/Flash; changed descriptor rejected
  with `robotfile_mismatch`; ESP32_C3/RPI_PICO templates compile/promote;
  compile without circuit blocked; inactive catalog blocked.
- Backend `tests/test_assistant.py` (9 tests): proposal validation rejects
  Arduino/C++/MicroPython sources and non-`c` languages, missing/dynamic
  RobotFile, descriptor mismatch, missing channel reference and invalid
  firmware pin; output validator retries/model correction; real DeepSeek local
  run with C template and photo.
- Backend `tests/test_playbook.py` (7 tests): Playbook validates C project
  static RobotFile, kit/steps, HTML/PDF, S3/local storage, retention, rejects
  incompatible language/code/projects including legacy `cpp`.
- Frontend `SimulatorPage.test.tsx`: legacy C++ and MicroPython projects and
  malformed/invalid localStorage are automatically removed and regenerated from
  the active C template without blocking banner or backend fixture reset; valid
  C project is preserved; compile sends circuit with `language: "c"`; template
  switch; assistant/Flash/Playbook flows. Current suite: **94 frontend tests in
  10 files**; ESLint, typecheck, build and `VITE_BASE_PATH=/device-manager/`
  build green.
- Backend total **211 Python tests**; ruff check/format green.
- Live verification recorded in `.docs/m3-test-evidence.md` after deploy.
