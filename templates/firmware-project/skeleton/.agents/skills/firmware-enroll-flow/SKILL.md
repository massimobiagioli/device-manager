---
name: firmware-enroll-flow
description: Implement or change the device's MQTT/TLS enrollment and the steady-state message loop (heartbeat, telemetry, commands) inside the BSP transport in src/bsp.c. Use when the firmware must enroll with Device Manager at magicbox.local or exchange messages on the dm/v1 topics.
---

# Firmware enrollment flow

Implement the device's first-contact enrollment and the steady-state message
loop over MQTT/TLS.

## Where the code goes

`include/bsp.h` is the read-only contract shared with the simulator and has no
enroll call: in the simulator, enrollment of a virtual device is done by the
platform. For a physical board, implement the transport inside `src/bsp.c`:
connect and enroll in `bsp_init()` (include `robotfile.h` there to send
`ROBOTFILE_YAML`), then map `bsp_telemetry_send`,
`bsp_transport_poll_command`, `bsp_transport_command_ack` and
`bsp_transport_command_result` to the topics below. `src/main.c` does not change.

## Steps

1. Connect to `magicbox.local:8883` over TLS with the enrollment credential.
2. Publish an `enroll` envelope on `dm/v1/enroll` (see `.docs/mqtt-topics.md`):
   `payload` carries `hardware_uid`, `name` and the static RobotFile YAML.
3. Subscribe to `dm/v1/enroll/{hardware_uid}/reply` and read the result.
4. On `accepted`, store `device_id` and `device_token` in non-volatile memory;
   the token is never logged or printed.
5. Subscribe to `dm/v1/{device_id}/down/command` and
   `dm/v1/{device_id}/down/register-ack`.
6. Send `heartbeat` every `heartbeat_interval_s` seconds and publish channel
   data on `dm/v1/{device_id}/up/channel/{channel}`.

## Checks before considering it done

- The token is never logged or printed.
- Enrollment is idempotent by `message_id`; a duplicate is handled once.
- On `already_enrolled`, the device does not overwrite its stored token.
