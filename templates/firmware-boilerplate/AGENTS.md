# AGENTS.md — Device firmware boilerplate (AI-ready)

Operating manual for an AI agent (or a developer) working on this device's
bare-metal firmware. This project is a **device firmware** for the Device
Manager platform at `magicbox.local`.

## What this project is

A bare-metal C firmware that runs on one board from the Device Manager catalog,
enrolls itself over MQTT with a static RobotFile, then sends heartbeats, channel
data and answers commands. It is a *device*, not a server.

- Hardware: `{{HARDWARE_CODE}}`
- Firmware code: `{{FIRMWARE_CODE}}`
- Firmware version: `{{FIRMWARE_VERSION}}`
- RobotFile: `src/robotfile.h` (`{{ROBOTFILE_NAME}}`)

## The rules that never change

- Everything in English: code, comments, docs, commit messages.
- **Bare-metal C only** (C11). No Arduino framework, no C++, no MicroPython.
  Library code is allowed only where the board SDK requires it (for example the
  ESP-IDF or RP2040 SDK); application code is plain C.
- The RobotFile is a **static top-level constant** in the source:
  `static const char ROBOTFILE_YAML[] = "..."`. It is never built at runtime,
  never read from a file, the network or an environment variable.
- Never commit secrets. The device token is stored hashed (or in secure storage)
  and never logged or printed.
- Address the platform as `magicbox.local`, never a fixed IP.

## Documents (read these first)

- [.docs/mqtt-topics.md](.docs/mqtt-topics.md) — the MQTT topic contract:
  enroll, heartbeat, channel data, command ack/result.
- [.docs/bare-metal-c.md](.docs/bare-metal-c.md) — how to write the firmware in
  bare-metal C and embed the static RobotFile.
- [.docs/hardware-compatibility.md](.docs/hardware-compatibility.md) — what a
  board must provide to be compatible with the platform.

## Skills

- `.agents/skills/firmware-enroll-flow.md` — implement the enrollment and
  message loop.
- `.agents/skills/robotfile-static-embed.md` — embed and keep the static
  RobotFile correct.

## Source layout

- `src/main.c` — bare-metal superloop (`bsp_init`, enroll, commands, telemetry).
- `src/robotfile.h` — the single static `ROBOTFILE_YAML` constant.
- `src/mqtt_client.c` — MQTT v1 enroll/heartbeat/command/telemetry wrapper.
- `src/telemetry.c`, `src/commands.c` — sensor read and command dispatch.
- `src/bsp.c`, `include/bsp.h` — Board Support Package boundary and portable
  mock implementation; bind to the board SDK's Wi-Fi/TLS and GPIO for hardware.
- `include/firmware_config.h` — `FIRMWARE_CODE`, hardware, version and pins.

## Commands

Run `make` (or `make help`) for the default help. Common targets:

- `make help` (or just `make`) — show the default help and board variables.
- `make build HW=ESP8266` — compile with the board toolchain.
- `make flash HW=ESP8266 PORT=/dev/ttyUSB0` — flash the connected device.
- `make build HW=RPI_PICO` / `make flash HW=RPI_PICO` — RP2040 build and flash.
- `make build HW=MOCK` — host test-lab build.
- `make clean` — remove build artifacts.

## Golden rules for AI changes

- AI helps, it does not decide. Every generated line is reviewed, understood,
  tested and justified.
- No hallucinated APIs, registers, pins or part numbers. Verify against the
  board SDK and the RobotFile schema in this repository.
- A change that touches the RobotFile must keep the static constant a valid
  YAML v1 document matching the selected hardware and firmware version.
