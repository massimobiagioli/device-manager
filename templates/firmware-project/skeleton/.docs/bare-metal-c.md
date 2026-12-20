# Writing the firmware in bare-metal C

The device firmware is plain C (C11). No Arduino, no C++, no MicroPython.
Use only the board SDK where the hardware requires it (for example ESP-IDF for
ESP32, RP2040 SDK for the Pico), and keep application code in standard C.

## Project layout

```
.
├── AGENTS.md
├── README.md
├── Makefile
├── project.json          # simulator round-trip (circuit + files)
├── robotfile.yaml        # editable RobotFile
├── .docs/
├── .agents/skills/       # <name>/SKILL.md agent skills
├── .vscode/              # build/flash tasks, IntelliSense
├── src/
│   ├── main.c            # application: init, superloop, GPIO, telemetry, commands
│   ├── robotfile.h       # the static ROBOTFILE_YAML constant
│   └── bsp.c             # BSP implementation (host MOCK + board stubs)
└── include/
    ├── bsp.h             # read-only BSP contract, same as the simulator
    └── broker_config.h   # MQTT broker host/port/topic
```

## The static RobotFile

The RobotFile lives as a static string in one header, for example
`src/robotfile.h`:

```c
#ifndef ROBOTFILE_H
#define ROBOTFILE_H

static const char ROBOTFILE_YAML[] =
    "robotfile: \"1\"\n"
    "name: {{ROBOTFILE_NAME}}\n"
    "hardware: {{HARDWARE_CODE}}\n"
    "firmware_version: \"{{FIRMWARE_VERSION}}\"\n"
    "heartbeat_interval_s: 30\n"
    "channels:\n"
    "  - name: telemetry\n"
    "    direction: uplink\n"
    "    qos: 1\n"
    "    fields:\n"
    "      - key: temperature\n"
    "        type: number\n"
    "        unit: degC\n"
    "        min: -40\n"
    "        max: 85\n"
    "        required: true\n"
    "commands:\n"
    "  - name: set_relay\n"
    "    params:\n"
    "      - name: on\n"
    "        type: boolean\n"
    "        required: true\n"
    "    timeout_s: 10\n";

#endif
```

Rules for this constant:

- It is a **single static top-level constant**, a valid YAML v1 document.
- `hardware` is the exact catalog code (`{{HARDWARE_CODE}}`);
  `firmware_version` is the exact catalog version (`{{FIRMWARE_VERSION}}`).
  The firmware code is `{{FIRMWARE_CODE}}`.
- Never build it at runtime, never read it from a file, the network or an
  environment variable, never concatenate or f-string it.
- Keep it in sync with the selected hardware and firmware. The server extracts
  and validates it; a mismatch, a missing constant, a duplicate or a dynamic
  build is a blocking error.

## Enrollment and message loop

1. Connect to `magicbox.local:8883` over TLS.
2. Publish `enroll` on `dm/v1/enroll` with `hardware_uid`, `name` and the
   `ROBOTFILE_YAML` content; subscribe to `dm/v1/enroll/{hardware_uid}/reply`.
3. Store the returned `device_id` and `device_token` in non-volatile memory.
4. Subscribe to `dm/v1/{device_id}/down/command` and
   `dm/v1/{device_id}/down/register-ack`.
5. Send `heartbeat` every `heartbeat_interval_s` seconds; publish channel data
   on `dm/v1/{device_id}/up/channel/{channel}`.
6. On a command, publish `command-ack` then `command-result`, deduping by
   `command_id`.

The generated `src/robotfile.h` already contains the exact static RobotFile for
`{{HARDWARE_CODE}}` `{{FIRMWARE_VERSION}}` (firmware code `{{FIRMWARE_CODE}}`).

## Golden rules

- Use `magicbox.local`, never a fixed IP.
- Do not log or print the device token.
- Keep message handlers idempotent; at-least-once delivery is expected.
