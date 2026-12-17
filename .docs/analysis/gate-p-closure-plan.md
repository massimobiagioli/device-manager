# Device Manager — Gate P Broker Isolation Closure Plan

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Gate P broker/device-identity closure requirements and verification |
| Version | 1.0 |
| Date | 2026-12-17 |
| Author | Suurbier (Security Expert) |
| Recipients | Neeskens (DevOps), Cruyff (Owner), Rep, Krol, Jongbloed |
| Status | **Open — real devices, actuators and production remain NO-GO until implemented and verified** |
| Scope | MagicBox RabbitMQ 4.3.7 MQTT/TLS broker and provisioning/rotation procedures; report-only for Security (infra changes belong to Neeskens/Cruyff) |

## 1. Why Gate P is still open

The M3 app layer now verifies a per-device `device_token` on every non-enroll
uplink and supports token rotation (ADR-0008). That blocks trivial
impersonation of an already-enrolled device, but it does **not** isolate MQTT
clients at the broker:

- `dm-enroll` is shared and can subscribe to `dm.v1.enroll.*.reply` (all
  enrollment replies, including plaintext `device_token`).
- `dm-test-device` is shared and can publish to every `dm.v1.*.up.*` topic and
  subscribe to every `dm.v1.*.down.*` topic (all downlink commands/params).
- Subscription queue permissions are `^mqtt-subscription-.*$` for shared test
  users, not device-scoped.
- TLS is server-authentication only (`ssl_options.verify = verify_none`,
  `fail_if_no_peer_cert = false`); anonymous MQTT is disabled and clients verify
  the MagicBox CA, but the broker does not authenticate a client certificate.
- M3-US-04 requires broker ACLs verified so a device can publish only on its
  own `up/` topics and subscribe only to its own `down/` and reply topics. That
  acceptance criterion is not met with the test users.

App-layer token verification is useful defense in depth, but a holder of the
shared test credentials can still steal new enrollment tokens, read all
command downlinks, and flood ingest topics. Therefore Gate P is a **High**
blocker for real hardware/production, not a documentation formality.

## 2. Target model (minimum Gate P closure)

Use one RabbitMQ/MQTT identity per device, scoped to its own topic tree, plus a
one-time enrollment identity per hardware UID. Keep existing app-layer device
tokens; require both MQTT credential and device token for non-enroll uplinks.

### 2.1 Runtime device user

For an enrolled device with UUID `<device_uuid>` and credential/client ID
`<client_id>` (for example the same identifier as the MQTT username):

- RabbitMQ user: `dm-dev-<device_uuid>` with a unique password from vault /
  out-of-band provisioning. Never shared between devices, never in git/chat/docs.
- General permissions on vhost `/`:
  - `configure`: `^mqtt-subscription-<client_id>qos1$` (scope exactly to the
    plugin-created subscription queue; verify the exact queue name on RabbitMQ
    4.3.7, including QoS variants used by the firmware).
  - `write`: `^(amq\.topic|mqtt-subscription-<client_id>qos1)$`
  - `read`: `^(amq\.topic|mqtt-subscription-<client_id>qos1)$`
- Topic permissions on exchange `amq.topic`:
  - `write`: `^dm\.v1\.<device_uuid>\.up\..*$`
  - `read`: `^dm\.v1\.<device_uuid>\.down\..*$`
- Firmware constraint: MQTT `client_id` must be that device's `<client_id>`
  (or a prefix allowed by the scoped regex), otherwise subscription queue
  creation is denied by design. Verify paho/device firmware supports this.
- The device UUID and hardware UID are constrained (`hardware_uid` matches
  `^[A-Za-z0-9_-]{8,64}$`, UUID is hex/hyphen), so they are safe inside these
  anchored regexes; still generate ACLs only from validated server-side values.

### 2.2 Enrollment identity per hardware UID

A new device must receive its token on its own reply topic without a shared
reader. Before first enrollment, provision a one-time user:
`dm-enroll-<hardware_uid>` (or a per-device bootstrap credential):

- Topic permissions on `amq.topic`:
  - `write`: `^dm\.v1\.enroll$`
  - `read`: `^dm\.v1\.enroll\.<hardware_uid>\.reply$`
- General permissions scoped to its subscription queue
  `^mqtt-subscription-<client_id>qos1$` (plus `amq.topic` write/read as above).
- Provision the credential out-of-band (vault/device provisioning station); do
  not reuse `dm-enroll` for real hardware.
- After first successful enrollment, disable/delete the bootstrap user
  (`dm-enroll-<hardware_uid>`) and keep only the runtime device user. If the
  enrollment reply is lost or the token must be recovered, use the operator
  `POST /api/v1/devices/{id}/rotate-token` flow and reprovision; a second
  enroll is rejected with `already_enrolled` and issues no token.

### 2.3 Server/test users

- Keep `dm-server` publish-only for `dm.v1.enroll.*.reply` and
  `dm.v1.*.down.*`; no read permission.
- Keep `dm-worker` limited to AMQP queues `dm.ingest*`, `dm.commands` and
  `amq.default`; not usable over LAN MQTT.
- For real devices/production, remove or disable shared test users
  `dm-enroll`, `dm-test-device` and `dm-smoke` after rotating their passwords
  (F-03 hygiene). `dm-test-device`/`dm-enroll` remain test-broker/test-lab only.
- Revoke/rotate the per-device MQTT user when a device is disabled,
  decommissioned, or its token is rotated as a compromise response. Coordinate
  app-token rotation and broker password rotation in the runbook.

### 2.4 TLS / mTLS decision

- Server-authentication TLS with MagicBox CA and hostname verification remains
  mandatory; no plaintext/anonymous MQTT. The current `verify_none` on the
  broker means "do not require a client certificate"; it is acceptable only if
  every device has a unique MQTT credential **and** topic isolation is verified.
- Optional stronger mode: mTLS with client certificates bound to device
  identity. Before claiming mTLS closure, confirm RabbitMQ 4.3.7 MQTT plugin
  supports the intended client-certificate authentication flow, enable
  `ssl_options.verify = verify_peer` and `fail_if_no_peer_cert = true`, bind
  the cert CN/identity to the device ACL, and test it with a real client.
  Do not document "mTLS enabled" until that test is recorded.

## 3. Provisioning and automation notes (Neeskens/Cruyff)

- The existing Ansible flow already applies general permissions and
  `/api/topic-permissions` via the management API (`roles/stacks/tasks/
  config_rabbitmq_mqtt.yml`). Extend it with a vault-driven loop/dictionary for
  per-device users, or add an explicit operator provisioning procedure using
  the same API fields:
  - `PUT /api/users/<user>`
  - `PUT /api/permissions/%2F/<user>` with scoped configure/write/read
  - `PUT /api/topic-permissions/%2F/<user>` for exchange `amq.topic` with
    per-device `write`/`read` regexes.
- No RabbitMQ admin password, device password or token in git, chat or logs.
  Source device credentials from vault/out-of-band provisioning; hash storage
  is handled by RabbitMQ.
- Document disable/rotate/delete steps in `.docs/operations-runbook.md` and the
  onboarding procedure. App code does not auto-provision RabbitMQ users in M3;
  make the manual/Ansible procedure explicit and repeatable, or add automatic
  provisioning in a later increment with its own security review.

## 4. Verification matrix (required evidence before Gate P closure)

Use two fake test devices A and B (or test-broker identities) with distinct
runtime credentials; keep secrets in env/vault, never in command output.

| # | Test | Expected result |
|---|------|-----------------|
| 1 | Device A connects TLS 8883 with A credential and validates MagicBox CA/hostname | Connected; no anonymous/plaintext accepted |
| 2 | A publishes `dm/v1/<A>/up/heartbeat` with A token | Accepted (or normal validation outcome), device A state/row updates |
| 3 | A publishes `dm/v1/<B>/up/heartbeat` (A credential, B token or any) | Broker denies; no message reaches `dm.ingest`/worker; no B state change |
| 4 | A subscribes `dm/v1/<B>/down/#`; server publishes a B command | Broker denies subscription / A receives no B downlink |
| 5 | A subscribes `dm/v1/<A>/down/#`; server publishes an A command | A receives its own downlink only |
| 6 | A subscribes `dm/v1/enroll/<B_uid>/reply`; B enrolls | A receives nothing; B receives its own reply/token only |
| 7 | A connects with B's MQTT username or shared `dm-enroll`/`dm-test-device` after removal | Login/publish/subscribe denied; shared test users absent or rotated |
| 8 | A connects with runtime credential but missing/wrong `device_token` on non-enroll uplink | App rejects `unauthorized` (token enforcement verified) |
| 9 | Operator rotates A token via API; A uses old token | Old token rejected; new token works after reprovisioning; audit has no plaintext token |
| 10 | Disable/revoke A broker user + rotate token; A reconnects | Denied/no valid uplinks; other device B unaffected |
| 11 | TLS/mTLS check (whatever mode chosen) | Recorded client verification result; no claim beyond tested mode |

Capture results (PASS/FAIL, date, commit/config hash, operator) in
`.docs/m3-test-evidence.md` or a dedicated Gate P verification note; do not
paste secrets. The security reviewer checks this evidence before removing the
Gate P NO-GO.

## 5. Closure criteria

- [ ] Per-device runtime MQTT users and topic permissions implemented and
  applied through deploy/procedure (not ad hoc UI-only).
- [ ] Per-hardware-UID enrollment credential isolated; shared `dm-enroll`
  unused/removed for real provisioning; enrollment reply readable only by the
  intended device.
- [ ] Shared `dm-test-device`/`dm-smoke` disabled or rotated for production;
  test credentials remain test-lab only.
- [ ] Verification matrix tests 1-10 PASS with recorded evidence; negative
  publish/subscribe tests explicitly demonstrated on the live broker.
- [ ] TLS mode decided and recorded (server-auth with per-device credentials is
  minimum; mTLS only if actually tested).
- [ ] Rotation/disable/decommission procedure includes both app token and MQTT
  credential; runbook updated.
- [ ] Neeskens implements/verifies infra; Cruyff accepts machine changes;
  Suurbier signs the recorded evidence. Until then real devices/actuators/
  production remain **NO-GO**.
