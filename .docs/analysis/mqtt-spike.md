# MQTT broker spike and test broker notes (M1-US-01)

Status: **passed** — RabbitMQ MQTT plugin accepted (see
[ADR-0005](../adr/adr-0005.md)). No application code was changed.

## Spike evidence

Validated on a disposable `rabbitmq:4.3.7-management` container and on the live
MagicBox RabbitMQ stack with the same configuration:

| Check | Result |
|-------|--------|
| Plugin bundled/enabled | `rabbitmq_mqtt` 4.3.7 enabled with `rabbitmq_management`, `rabbitmq_prometheus`; `enabled_plugins` has no comments (RabbitMQ rejects comments) |
| Listeners | `mqtt/ssl` on `0.0.0.0:8883`; `amqp/ssl` on `0.0.0.0:5671` (container), published to host only on loopback `127.0.1.1:5671`; plaintext MQTT `mqtt.listeners.tcp = none` |
| TLS | `magicbox.local` certificate signed by the MagicBox CA; hostname verified from clients; AMQPS verified against SAN `magicbox` |
| Anonymous access | refused (CONNECT rejected on the disposable spike) |
| QoS 1 & persistence | PUBLISH QoS 1 acknowledged with PUBACK; `delivery_mode=2`; payload survived broker restart in the disposable spike; durable queue in production |
| Topic routing | MQTT `dm/v1/test-device/up/heartbeat` delivered to `dm.ingest` with routing key `dm.v1.test-device.up.heartbeat`; live smoke passed with marker visible in queue |
| F-01 narrowed binding | `dm.ingest` bound only to `dm.v1.enroll` and `dm.v1.*.up.#`; old `dm.v1.#` removed. A `dm-server` reply on `dm/v1/enroll/test-device/reply` was acked and **did not** enter `dm.ingest`; an enrollment publish on `dm/v1/enroll` did enter it |
| ACL | MQTT users have general write/read on `amq.topic`, plus topic permissions; subscribers (`dm-enroll`, `dm-test-device`) also have configure/write/read on `^mqtt-subscription-.*$` (RabbitMQ refuses SUBSCRIBE/bind otherwise). `dm-test-device` publish on its UUID `up/` topic acked; publish on `dm/v1/enroll` and on a `down/` topic was refused (connection closed). SUBSCRIBE tested with paho: SUBACK granted QoS 1 and replies/downlinks delivered |
| Worker AMQPS | `dm-worker` connected to `magicbox:5671` with CA/hostname verification; retry.1 message TTL-dead-lettered to `dm.ingest` with `delivery_mode=2` and was consumed; DLQ publish/consume passed |
| Management read | `dm-smoke` (monitoring tag, read `dm.ingest`) reads queued messages through `https://magicbox.local/rabbitmq/api/...` |
| Max packet | `mqtt.max_packet_size_authenticated = 131072` (128 KiB) for 64 KiB RobotFile + overhead; unauthenticated 16384 |

## Test broker details

- **Host / port / transport:** `magicbox.local:8883`, MQTT over TLS with the
  MagicBox CA. No plaintext 1883 listener.
- **AMQPS for worker:** `magicbox:5671`, vhost `/`, TLS with same CA; host
  alias `magicbox` resolves to `127.0.1.1` locally and matches the certificate
  SAN. Published loopback only.
- **Vhost / exchange:** `/`, `amq.topic`.
- **Durable queues:** `dm.ingest`; `dm.ingest.dlq`;
  `dm.ingest.retry.1..3` (TTL 1000/5000/25000 ms, DLX `""` routing key
  `dm.ingest`).
- **Bindings on `dm.ingest`:** `dm.v1.enroll` and `dm.v1.*.up.#` only
  (no `dm.v1.#`). MQTT topics use `/`; RabbitMQ routing keys use `.`:
  `dm/v1/...` -> `dm.v1...`.
- **Test users and ACLs** (credentials in the Ansible vault, never here):
  - `dm-enroll`: configure/write/read `^mqtt-subscription-.*$` plus write/read
    `^amq\.topic$`; topic write `^dm\.v1\.enroll$`, read
    `^dm\.v1\.enroll\..*\.reply$` (test-only shared credential; Gate P requires
    per-device ACLs).
  - `dm-test-device`: configure/write/read `^mqtt-subscription-.*$` plus
    write/read `^amq\.topic$`; topic write `^dm\.v1\..*\.up\..*$`, read
    `^dm\.v1\..*\.down\..*$` (isolated test broker only).
  - `dm-server`: configure `^$`; general write/read `^amq\.topic$`; topic
    write `^(dm\.v1\.enroll\..*\.reply|dm\.v1\..*\.down\..*)$`, read `^$`.
  - `dm-smoke`: monitoring tag; configure/write `^$`; read `^dm\.ingest$`
    (management API only).
  - `dm-worker`: configure/read `^dm\.ingest(\.dlq|\.retry\.[1-3])?$`;
    write `^(dm\.ingest(\.dlq|\.retry\.[1-3])?|amq\.default)$` (default
    exchange is reported as `amq.default` by ACL checks).
- **Credential locations:**
  - Canonical secrets: Ansible vault in the MagicBox infrastructure repo,
    keys `vault_rabbitmq_mqtt_enroll_password`,
    `vault_rabbitmq_mqtt_test_device_password`,
    `vault_rabbitmq_mqtt_smoke_password`,
    `vault_rabbitmq_server_password`,
    `vault_rabbitmq_worker_password`.
  - Smoke client env: `/var/lib/openbot/OpenBot/Shared/device-manager/.env.local`
    (0600, git-ignored; `dm-test-device` + `dm-smoke`).
  - App/worker env: `/var/lib/openbot/OpenBot/Shared/device-manager/.env.app.local`
    (0600, git-ignored; `QUEUE_*` -> `dm-worker` via AMQPS, `MQTT_*` ->
    `dm-server`, `MQTT_ENROLL_*` -> `dm-enroll`, `FAKE_DEVICE_MQTT_*` ->
    `dm-test-device`). `.env.local` is not overwritten.
  - `.env.example` documents variable names with no secrets.
  - CA certificate (public): `/var/lib/openbot/OpenBot/Shared/device-manager/magicbox-ca.crt`.
- **Firewall:** UFW is active; TCP 8883 is allowed from the LAN via
  `firewall_lan_tcp_ports` and the DOCKER-USER LAN rule. AMQP 5672,
  AMQPS 5671 and management 15672 are bound to loopback only.
- **Constraints:** TLS is server-auth only (no mTLS); `verify_none` is
  intentional. Shared test credentials and the test-device wildcard are not
  for production; Gate P covers per-device ACLs and device token verification.

## Smoke test (how Rep/QA connect safely)

From the project folder, using the git-ignored test env and the public CA:

```bash
set -a
. /var/lib/openbot/OpenBot/Shared/device-manager/.env.local
set +a
python3 "/var/lib/openbot/OpenBot/Shared/device-manager/scripts/mqtt_smoke.py"
```

In the git repository the same script is `scripts/mqtt_smoke.py`. It connects
over TLS to `magicbox.local:8883` as `dm-test-device`, publishes one QoS 1
JSON message on `dm/v1/test-device/up/heartbeat`, and polls the management API
as `dm-smoke` until the message appears in `dm.ingest`. It prints the marker,
routing key and queue; it never prints passwords.

Live result (2026-12-17):

```
-> connecting to mqtts://magicbox.local:8883 as dm-test-device
-> published QoS 1 message marker=smoke-0602c122107d on dm/v1/test-device/up/heartbeat
OK: MQTT message reached queue dm.ingest (routing_key=dm.v1.test-device.up.heartbeat, marker=smoke-0602c122107d)
```
