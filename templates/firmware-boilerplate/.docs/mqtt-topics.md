# MQTT topics and message contract

The device talks to Device Manager over MQTT (TLS) on `magicbox.local:8883`.
This document is the developer reference for the v1 protocol used by firmware
`{{FIRMWARE_CODE}}` for `{{HARDWARE_CODE}}` `{{FIRMWARE_VERSION}}`.

## Broker

- Host `magicbox.local`, port `8883`, MQTT over TLS.
- The device authenticates with an enrollment credential on first contact and,
  after enrollment, with per-device credentials (Gate P). MQTT client id is the
  `hardware_uid` before enrollment and the `device_id` after.

## Topics

| Topic | Direction | QoS | Purpose |
|-------|-----------|-----|---------|
| `dm/v1/enroll` | device → server | 1 | First-contact enrollment (`hardware_uid` + RobotFile). |
| `dm/v1/enroll/{hardware_uid}/reply` | server → device | 1 | Enrollment result (`device_id`, token, or error). |
| `dm/v1/{device_id}/up/register` | device → server | 1 | Re-registration / descriptor update. |
| `dm/v1/{device_id}/down/register-ack` | server → device | 1 | Registration result/error. |
| `dm/v1/{device_id}/up/heartbeat` | device → server | 0 | Liveness signal. |
| `dm/v1/{device_id}/up/channel/{channel}` | device → server | 0/1 | Data on a declared uplink channel. |
| `dm/v1/{device_id}/up/command-ack` | device → server | 1 | Command accepted/rejected. |
| `dm/v1/{device_id}/up/command-result` | device → server | 1 | Command outcome. |
| `dm/v1/{device_id}/down/command` | server → device | 1 | Command to execute. |

`{device_id}` is server-assigned; `{hardware_uid}` matches
`^[A-Za-z0-9_-]{8,64}$`; `{channel}` is declared in the RobotFile.

## Common uplink envelope

Every uplink message is a JSON envelope:

```json
{
  "spec_version": "1",
  "message_id": "0b0f0b9e-6f1a-4f0e-9d7e-6f5c1a2b3c4d",
  "type": "channel_data",
  "device_id": "d3f1c2a4-8b7e-4c1a-9f20-1a2b3c4d5e6f",
  "channel": "telemetry",
  "sent_at": "2026-12-17T14:00:12Z",
  "payload": { "temperature": 21.5, "relay_on": true }
}
```

- `message_id`: UUID v4, fresh per published message.
- `type`: `enroll`, `register`, `heartbeat`, `channel_data`, `command_ack`,
  `command_result`.
- `sent_at`: RFC 3339 UTC, informational only; the server's receive time is
  authoritative.
- `payload`: type-specific (see below). For `enroll`, `device_id` is absent.

## Payloads

**Enroll** (`dm/v1/enroll`): `payload` = `{ "hardware_uid", "name",
"robotfile" }`. `robotfile` is the parsed YAML object (or YAML text) of the
static RobotFile. Reply carries `device_id`, `device_token` (one-time, store it
safely) and `heartbeat_interval_s`.

**Heartbeat** (`up/heartbeat`): `payload` = `{ "uptime_s", "firmware_version" }`.

**Channel data** (`up/channel/{channel}`): `type: "channel_data"`, `channel`
set to the channel name, `payload` validated strictly against the channel
fields (extra fields rejected).

**Command ack** (`up/command-ack`): `payload` =
`{ "command_id", "status": "accepted"|"rejected", "reason" }`.

**Command result** (`up/command-result`): `payload` =
`{ "command_id", "status": "succeeded"|"failed", "result", "error" }`.

**Command downlink** (`down/command`): server → device JSON with `command_id`,
`device_id`, `name`, `params`, `issued_at`, `expires_at`. The device dedupes
execution by `command_id` and remembers recently executed ids for at least the
command timeout window.

## Delivery semantics

- At-least-once end to end (QoS 1 + durable queue); exactly-once is not
  promised. The device must be idempotent.
- Ordering is not relied upon; the server uses its own receive time.
- The device must not depend on a fixed IP; use `magicbox.local`.
