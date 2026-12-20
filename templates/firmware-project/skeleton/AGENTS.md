# AGENTS.md — Device firmware project (AI-ready)

Operating manual for an AI agent (or a developer) working on this device's
bare-metal firmware. This project is a **device firmware** for the Device
Manager platform at `magicbox.local`.

## What this project is

A bare-metal C11 firmware for one board of the Device Manager catalog. It is a
*device*, not a server.

- Hardware: `{{HARDWARE_CODE}}`
- Firmware code: `{{FIRMWARE_CODE}}`
- Firmware version: `{{FIRMWARE_VERSION}}`
- RobotFile: `src/robotfile.h` (editable copy: `robotfile.yaml`)

This exact package comes from two places and is always the same layout:

- **Firmware catalog → Scarica Boilerplate**: the starting project.
- **Circuit simulator → Esporta progetto**: the same project with the code,
  RobotFile and circuit edited in the simulator.

`project.json` lets **Importa progetto** in the simulator load it back. See
[.docs/project-package.md](.docs/project-package.md).

## Quick start

```sh
make                 # help (default target)
make flash           # build + flash for HW={{HARDWARE_CODE}}
make flash HW=MOCK   # virtual test-lab board: no hardware, only a C compiler
make run HW=MOCK     # run the firmware on this computer (Ctrl+C to stop)
make doctor          # check the toolchain for HW
```

In VS Code: **Terminal → Run Build Task** runs `Firmware: flash`.

## The rules that never change

- Everything in English in code and comments; user-facing notes may be Italian.
- **Bare-metal C only** (C11). No Arduino framework, no C++, no MicroPython.
  Board SDK code is allowed only behind the BSP (`src/bsp.c`).
- The RobotFile is a **static top-level constant**:
  `static const char ROBOTFILE_YAML[] = "..."`. It is never built at runtime,
  never read from a file, the network or an environment variable.
- `include/bsp.h` is the read-only BSP contract shared with the simulator. Do
  not change it: `src/main.c` must only call the functions it declares.
- Never commit secrets. The device token is stored hashed (or in secure
  storage) and never logged or printed.
- Address the platform as `magicbox.local`, never a fixed IP.

## Documents (read these first)

- [.docs/project-package.md](.docs/project-package.md) — package layout,
  simulator round-trip, what you may edit.
- [.docs/toolchains.md](.docs/toolchains.md) — compilers and flashers per board.
- [.docs/mqtt-topics.md](.docs/mqtt-topics.md) — the MQTT topic contract.
- [.docs/bare-metal-c.md](.docs/bare-metal-c.md) — writing the firmware in
  bare-metal C and embedding the static RobotFile.
- [.docs/hardware-compatibility.md](.docs/hardware-compatibility.md) — what a
  board must provide to be compatible with the platform.

## Skills

- `.agents/skills/firmware-enroll-flow.md` — implement enrollment and the
  message loop behind the BSP transport.
- `.agents/skills/robotfile-static-embed.md` — keep the static RobotFile correct.

## Source layout

- `src/main.c` — application: startup, superloop, GPIO logic, telemetry and
  commands (the file edited in the simulator).
- `src/robotfile.h` — the single static `ROBOTFILE_YAML` constant.
- `include/broker_config.h` — MQTT broker host, port, topic, event format.
- `include/bsp.h` — read-only BSP contract (same as the simulator).
- `src/bsp.c` — BSP implementation: host/MOCK version; bind to the board SDK
  for physical hardware.
- `robotfile.yaml` — editable RobotFile; re-import in the simulator to
  regenerate `src/robotfile.h`.
- `project.json` — circuit and project metadata for the simulator round-trip.

## Golden rules for AI changes

- AI helps, it does not decide. Every generated line is reviewed, understood,
  tested and justified.
- No hallucinated APIs, registers, pins or part numbers. Verify against the
  board SDK and the RobotFile schema.
- A change to the RobotFile keeps `src/robotfile.h` and `robotfile.yaml` in
  sync, a valid YAML v1 document matching hardware and firmware version.
- Before calling a change done: `make build HW=MOCK` compiles without warnings
  and `make run HW=MOCK` behaves as expected.
