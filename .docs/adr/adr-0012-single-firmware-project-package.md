# ADR-0012: One firmware project package for the boilerplate and the simulator export

- **Date:** 2026-12-20
- **Deciders:** Owner, Israel (freelance Tech Lead)

## Status
Accepted. Amends [ADR-0011](adr-0011-firmware-boilerplate.md).

## Context
Two downloads give the operator a firmware project to open in VS Code:
"Scarica Boilerplate" on the Firmware catalog page and "Esporta progetto" in
the circuit simulator. They had drifted apart:

- the boilerplate (server-side, `templates/firmware-boilerplate/`) shipped a
  different firmware (its own MQTT client, telemetry and command modules and a
  different `bsp.h`) from the one the simulator compiles;
- the export (built in the browser) was a flat ZIP with `main.c`,
  `robotfile.h`, `broker_config.h`, `bsp.h`, `README.md`, `robotfile.yaml` and
  `project.json`: no `Makefile`, no `AGENTS.md`, no `.docs/` or `.agents/`.

The owner's requirement: both buttons give the same package, with the AI
harness, and the flow is "download → open in VS Code → `make flash` → it
works".

## Decision
- One server-side builder, `app/firmware_package.py`, renders both downloads
  from `templates/firmware-project/` (`skeleton/` for the harness, BSP and
  build files; `defaults/` for the files of a new simulator project).
- Same layout for both:
  `AGENTS.md`, `README.md`, `Makefile`, `project.json`, `robotfile.yaml`,
  `.gitignore`, `.docs/`, `.agents/skills/`, `.vscode/`, `src/main.c`,
  `src/robotfile.h`, `src/bsp.c`, `include/bsp.h`, `include/broker_config.h`.
- Only the project files differ: the boilerplate holds a new simulator project
  for the firmware's board (the catalog template source split exactly as the
  simulator splits it); the export holds the project as edited in the
  simulator, plus its circuit in `project.json`. The simulator sends its files
  to `POST /api/v1/simulator/project-package` (CSRF header, request size
  limit, `extra="forbid"` schema) and downloads the ZIP.
- `include/bsp.h` is always the simulator's read-only BSP contract, so
  `src/main.c` compiles unchanged in the simulator and in the package.
  `src/bsp.c` implements it for `BOARD_MOCK` on the host (GPIO in memory, real
  time, MQTT printed on stdout) and as no-op stubs for physical boards.
- `Makefile`: `help` (default), `doctor`, `build`, `flash`, `run` (MOCK),
  `clean`; `HW` defaults to the project's board. `.vscode/tasks.json` makes
  "Firmware: flash" the default build task.
- The simulator import reads the package layout (`src/`, `include/`) and still
  accepts legacy flat exports.
- A shared golden fixture
  (`frontend/src/simulator/__fixtures__/default-project.json`) is checked by
  both test suites so the Python defaults cannot drift from the simulator.

## Alternatives
- **Build the export in the browser with the full harness:** rejected — the
  harness, Makefile and BSP would exist twice (TypeScript and template files)
  and drift again.
- **Keep the separate boilerplate firmware:** rejected — code written in the
  simulator would not drop into the boilerplate, which is the drift the owner
  reported.
- **Ship vendor SDK startup code and linker scripts for each board:** deferred
  — real hardware stays NO-GO until the hardware gate; the package documents
  the toolchains instead.

## Consequences
- Easier: one reviewed template and one code path; a fix to the harness or the
  Makefile reaches both downloads; `make flash HW=MOCK` / `make run HW=MOCK`
  work out of the box with any host C compiler.
- Requires: the simulator export needs the backend (it is no longer offline);
  keeping `bsp.h` and the defaults in sync with `frontend/src/simulator/files.ts`
  (guarded by tests).
- Limits: on ESP8266 / RPI_PICO `make flash` needs the board toolchain
  (`make doctor` says what is missing) and the BSP stubs must be bound to the
  board SDK before the firmware does anything on real hardware.
