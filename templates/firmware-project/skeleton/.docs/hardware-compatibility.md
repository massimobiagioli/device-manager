# Hardware compatibility guidelines

This is what a board must provide to be a first-class device on Device Manager.
Follow these rules when developing or validating a new board.

## Board identity

- A stable `hardware_uid` burned or provisioned on the board (often derived from
  the MAC), matching `^[A-Za-z0-9_-]{8,64}$`.
- This firmware targets **hardware code** `{{HARDWARE_CODE}}` and **firmware
  version** `{{FIRMWARE_VERSION}}` (firmware code `{{FIRMWARE_CODE}}`). Both
  must exist and be active in the catalog, and the firmware must belong to that
  hardware.

## Connectivity

- MQTT over TLS to `magicbox.local:8883` (hostname, never a fixed IP).
- The device stores the enrollment credential, then the per-device
  `device_id` + token, in non-volatile memory.

## Firmware

- Bare-metal C (C11), not Arduino and not MicroPython.
- A single static `ROBOTFILE_YAML` constant describing the device type, valid
  YAML v1, with `hardware` and `firmware_version` exactly matching the catalog.
- Declared channels (uplink) and commands with fields, types, bounds and timeouts
  that match the real hardware capabilities.
- Idempotent message handling and command dedupe by `command_id`.

## Pinout and circuit

- Every pin, wire and channel used by the firmware or the RobotFile must exist
  in the board's pinout. Unknown or mismatched pins are a blocking error.
- The circuit (components, wires, board) must match the selected hardware and
  firmware. This check is not cosmetic; it runs server-side on compile, save,
  promotion, flash and assistant proposals.

## Safety and security

- Do not ship or print secrets (tokens, credentials).
- Validate every input; respect the payload size limits.
- A device with inactive or unknown hardware/firmware is rejected and never
  appears as compatible.
