# Device Manager — M1 Security Review (Design)

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M1 security review (design, pre-test) |
| Version | 1.0 |
| Date | 2026-12-17 |
| Author | Suurbier (Security Expert) |
| Reviewers / recipients | Krol (Software Analyst), Rep (Lead Dev), Neeskens (DevOps), Cruyff (Owner) |
| Scope | `functional-technical-analysis.md` v0.2, `.docs/analysis/implementation-plan.md` v1.1 (M1), `.docs/analysis/mqtt-spike.md`, `.docs/adr/adr-0005.md`, and the RabbitMQ MQTT configuration currently prepared in the MagicBox infra repo |
| Status | Conditional GO for M1 fake-device tests on an isolated test setup; **NO-GO for enrolling real devices or production traffic** until Gate P items are closed. **Post-test closure addendum in section 10.** |

> Historical document (M1 design snapshot). The app-level 401/403 authentication
> gate discussed here was later implemented in M3 and then removed per owner
> directive; the current single-user zero-login posture, open production
> access-control finding M3-SEC-09 and Gate P status are in
> [m3-security-review.md](m3-security-review.md) v2.0.

## 1. Verdict

**M1 tests may start only after the Gate T Must-fix items below are verified.** With the
current design documents and the prepared broker configuration, the highest risk is not
the YAML parser: it is the **plaintext device token path**.

Two findings are blocking beyond the fake-device sandbox:

1. **Enrollment replies are routed back into `dm.ingest`.** The queue binding is
   `dm.v1.#`, and the MQTT plugin publishes to `amq.topic`. The server's own reply
   `dm/v1/enroll/{hardware_uid}/reply` therefore matches the ingest binding and lands
   in `dm.ingest` with the plaintext `device_token`. The token can then be read by the
   worker, the `dm-smoke` management user, logged, or persisted as a rejected message.
2. **The shared `dm-enroll` user can read every enrollment reply.** Its topic read
   permission is `^dm\.v1\.enroll\..*\.reply$`, so any device holding the shared
   enrollment credential can subscribe to another device's reply and steal its token.
   In addition, M1 has no per-device broker authentication and does not verify the
   device token on ingest; FR-12's "device token verification" is deferred to M3.

Neither finding prevents a **throwaway fake-device test** on isolated test data if no
real token or real device is involved, but both must be fixed before real devices are
enrolled. I also found an infrastructure exposure that should be fixed before tests:
the test MQTT users have broad general RabbitMQ permissions while AMQP `5672` and the
management UI `15672` are published on all host interfaces and UFW is inactive.

## 2. What is already good

- TLS-only MQTT listener on `8883`, no plaintext `1883`, anonymous access refused and
  hostname-verified connections validated by the spike.
- Device token is not stored in plaintext in the data model; `device_credentials`
  stores `token_hash` only. API does not expose credentials.
- Safe YAML loading, strict schema, size limits, canonical SHA-256 and unknown-key
  rejection are explicit in the analysis and in M1-US-03.
- `.env.local` is mode `0600` and `.env.example` contains placeholders only; test
  credentials are referenced from the Ansible vault and not from the docs.
- The smoke script uses TLS with the MagicBox CA and does not print passwords.
- Queue durability, manual ack after commit, idempotency and DLQ are part of M1-US-07.

## 3. Findings summary

| ID | Severity | Area | Finding | Gate |
|----|----------|------|---------|------|
| F-01 | Critical | Queue/binding | `dm.v1.#` routes server replies, including `enroll_ack` with the plaintext token, back into `dm.ingest` | Gate T |
| F-02 | Critical | Broker ACL | Shared `dm-enroll` can read all `dm/v1/enroll/+/reply`; shared credential can steal tokens and M1 has no per-device auth | Gate P (Gate T condition for test isolation) |
| F-03 | High | Infra/permissions | Test users have `configure/write/read: ".*"`; AMQP `5672` and management `15672` are exposed on all interfaces while UFW is inactive | Gate T (infra) |
| F-04 | High | Token | Token generation, hashing, non-logging, `already_enrolled`, duplicate-enroll and one-time issuance rules are not yet pinned down in code/tests | Gate T |
| F-05 | High | Identity | `device_token` is never verified on MQTT ingest in M1 (deferred to M3-US-04); FR-12 says Must | Gate P / scope decision |
| F-06 | High | YAML/limits | Safe YAML 1.2 parsing, duplicate-key/anchor rejection, byte limits before parsing and alignment with broker `max_packet_size` remain to be implemented | Gate T |
| F-07 | High | Secrets | Log/error/API redaction, `SecretStr`, fail-closed config and `.dockerignore` need explicit acceptance tests | Gate T |
| F-08 | Medium | TLS/clients | Every worker/client must verify CA and hostname; no insecure TLS fallback or default credentials | Gate T |
| F-09 | Medium | Topic validation | Worker must bind identity to topic path and reject topic/envelope mismatches and invalid topic segments | Gate T |
| F-10 | Medium | API input | M1 read API needs strict UUID/enum/pagination/time validation, sanitized RFC 7807 errors and confirmed Kong auth | Gate T |
| F-11 | Medium | Test isolation | Fake-device guard and test broker separation are not strong enough for a shared `/` vhost with production queue | Gate T condition / Gate P |
| F-12 | Low | Documentation | "One-time token" wording and token-loss recovery on reply-publish failure need clarification and owner acceptance | Gate T / Gate P |

## 4. Must-fix before M1 tests (Gate T)

### [ ] F-01 — Critical: stop enrollment replies from entering `dm.ingest`

**Evidence in the prepared infra:** `config_rabbitmq_mqtt.yml` binds `dm.ingest` to
`amq.topic` with routing key `dm.v1.#`; the worker replies on `dm/v1/enroll/.../reply`
using the same exchange. A message published by the server matches its own ingest
binding. The `enroll_ack` contains the plaintext `device_token`, so the token enters
the durable queue, is visible to the worker and to `dm-smoke`, and can be persisted in
`messages`/DLQ or logged.

**Required fix (Neeskens + Rep):**
- Narrow the ingest binding to actual uplink topics, for example two bindings:
  `dm.v1.enroll` and `dm.v1.*.up.#` (or route server replies on an exchange/topic prefix
  that is not bound to `dm.ingest`), and keep downlink/reply topics out of the queue.
- Make the worker accept only the M1 uplink topic shapes and reject/ignore replies and
  downlink topics without logging their body.
- Add an acceptance test asserting that after an enrollment the plaintext token does
  not appear in `dm.ingest`, `dm.ingest.dlq`, the `messages` table, or application logs.
- Re-run the MQTT smoke check after the binding change; it must still reach
  `dm.ingest` for `dm/v1/test-device/up/heartbeat`.

**Why Gate T:** this directly affects the first enrollment integration test. Even a
test token must not land in the queue/logs, because it would validate the wrong path.

### [ ] F-02 — Critical: enrollment reply ACL and shared credential

**Evidence in the prepared infra:** `stacks_rabbitmq_mqtt_users` gives `dm-enroll`
read permission `^dm\.v1\.enroll\..*\.reply$`, which matches every device's reply.
The enrollment credential is shared fleet-wide (analysis risk register, Q4/Q9 open).

**Required fix (Neeskens + Cruyff for infra; Rep for app):**
- Before any real device enrollment, use per-device broker credentials or a
  per-device reply ACL so a device can read only its own
  `dm/v1/enroll/{hardware_uid}/reply` (for example one RabbitMQ user per device or an
  equivalent dynamic/auth-backend design). Shared credential plus wildcard reply read
  is not acceptable for real tokens.
- For M1 tests only: use throwaway test data and do not enroll any real device or mix
  production credentials/vhost with fake-device runs. Treat test tokens as public.
- Clarify whether `dm-enroll` still needs read access to replies in the test setup,
  and confirm the final ACL matches the chosen fix.
- If the chosen design cannot isolate reply topics, do not send a long-lived bearer
  token in the enrollment reply; choose another token delivery/authentication design
  before Gate P.

**Why Gate P:** a stolen token lets an attacker impersonate a device on its topics.
**Gate T condition:** test-only credentials and throwaway tokens, no real devices.

### [ ] F-03 — High: RabbitMQ permissions and host exposure

**Evidence in the prepared infra:**
- `roles/stacks/vars/main.yml` sets general permissions `configure: ".*"`,
  `write: ".*"`, `read: ".*"` on `dm-enroll` and `dm-test-device`, with topic
  permissions added on top. These shared test credentials can potentially use AMQP
  directly, bypassing the MQTT topic ACL (for example to consume `dm.ingest`).
- `roles/stacks/templates/rabbitmq.yml.j2` publishes `5672:5672` and `15672:15672`
  on all interfaces (no `127.0.0.1:` bind), and UFW is currently inactive. The
  management endpoint is also routed through Kong under `/rabbitmq`.

**Required fix (Neeskens + Cruyff, report to owner):**
- Bind RabbitMQ AMQP `5672` and management `15672` to `127.0.0.1` (or restrict them
  with firewall/network policy); expose only `8883` to the LAN where devices need it.
- Review and reduce general RabbitMQ permissions for MQTT test users if the plugin
  does not require them; ensure test users cannot declare/bind/consume queues over
  AMQP. Verify `dm-smoke` remains read-only and authenticated.
- Confirm Kong `/rabbitmq` is authenticated and that no unauthenticated management
  endpoint is reachable from the LAN. Do not enable UFW without the required allow
  rules (SSH, front-door ports, OpenBot, `8883`), per project rules.
- Until fixed, treat `.env.local` test credentials as exposed to the LAN and rotate
  them after the fix (vault + `make deploy --tags stacks`).

### [ ] F-04 — High: token lifecycle rules (M1-US-04)

**Must be pinned down in code and tests before tests run (Rep):**
- [ ] Generate the token with a CSPRNG, at least 256 bits of entropy, opaque and
  URL-safe (for example `secrets.token_urlsafe(32)`). Do not derive it from
  `hardware_uid`, device metadata or a password-like scheme.
- [ ] Return the plaintext token only in the accepted `enroll_ack`; never store it in
  the database, queue, logs, metrics, API responses, error details or fingerprints.
- [ ] Store only a hash at rest. With a 256-bit random token, SHA-256 is acceptable;
  an HMAC-SHA-256 with a vault-held pepper is a valid stronger option. Never use a
  reversible encoding; use constant-time comparison where a comparison is needed.
- [ ] `already_enrolled` must be returned for an existing `hardware_uid` with **no**
  `device_id`, **no** token and **no** mutation of the existing descriptor/device.
  Log the outcome without the token.
- [ ] Duplicate delivery by `message_id` must produce one device and one descriptor.
  It must not issue a second token. Define the reply for the duplicate case
  explicitly (`already_enrolled` with no token is acceptable); do not make the device
  believe it received a usable token when it did not.
- [ ] Handle concurrent enrollment races with the unique `hardware_uid` constraint;
  on conflict treat the loser as `already_enrolled` and issue no token.
- [ ] Validate `hardware_uid` against `^[A-Za-z0-9_-]{8,64}$` **before** using it in
  the reply topic; reject mismatches between topic, envelope and payload fields.
- [ ] Document token terminology: it is a long-lived per-device bearer credential
  issued once at enrollment, not a single-use token. The word "one-time" in the
  analysis must not lead to it being consumed on first use.
- [ ] Tests must prove: plaintext token appears only in the accepted ack; DB has only
  the hash; logs do not contain the token (use a canary token in tests); rejected,
  duplicate and `already_enrolled` paths contain no token.

### [ ] F-06 — High: safe YAML parsing and payload limits (M1-US-03/04/07)

**Required fix (Rep):**
- [ ] Parse RobotFile with a safe loader only: no `yaml.load` without SafeLoader, no
  custom tags, no Python object construction. Reject tags/anchors/aliases or cap alias
  expansion and document depth/node limits.
- [ ] Reject duplicate keys, unknown keys, duplicate channel/command/field names,
  non-string mapping keys, non-finite numbers (`NaN`/`Infinity`), wrong scalar types
  and bool/int coercion (`yes`/`on`/`01` must not silently become booleans/integers).
- [ ] Meet "YAML 1.2" explicitly. PyYAML is YAML 1.1; if PyYAML is used, either use a
  YAML 1.2-capable safe parser or document and test the resolution rules so the
  contract is unambiguous.
- [ ] Apply byte limits **before** decoding/parsing: normal envelope ≤ 16 KiB,
  enroll/register ≤ 64 KiB. Also cap JSON nesting/field counts and reject oversized
  bodies before JSON parsing.
- [ ] Align the 64 KiB limit with the broker: `mqtt.max_packet_size_authenticated =
  65536` includes MQTT overhead, so an enroll/register JSON envelope plus 64 KiB
  RobotFile can exceed the broker limit. Set the application limit at or below what
  the broker accepts, or raise the broker limit deliberately and document both numbers.
- [ ] Validation failures are permanent: acknowledge as rejected, do not retry, do not
  loop, and do not store the full rejected payload in logs or retry/DLQ metadata.
  Log error code/path and content hash (truncated) only.
- [ ] Add negative tests for: oversized just below/above, duplicate keys, custom tags,
  alias/anchor bomb, invalid UTF-8, NUL/control characters, deep nesting, YAML
  bool/int tricks, unknown keys and duplicate names. Verify canonical hash stability
  with reordered keys and that no device/descriptor rows are created on rejection.

### [ ] F-07 — High: no secrets in logs, API or errors

**Required fix (Rep; Neeskens for infra logs):**
- [ ] Structured logs must redact tokens, passwords, DSNs, authorization headers,
  MQTT/RabbitMQ credentials, enrollment ack payloads and raw RobotFile content.
  Never enable debug logging of paho, pika, SQLAlchemy parameters or HTTP headers in
  production/test runs; sanitize their loggers.
- [ ] Use `SecretStr`/non-serializable settings fields for passwords and DSNs; ensure
  `repr`/`model_dump`/exception formatting does not expose them.
- [ ] Fail closed when required credentials are missing. No `guest/guest`, empty-password
  fallback, or hardcoded development password that could reach the test broker.
- [ ] Error replies and RFC 7807 responses must contain no stack traces, SQL,
  internal exception strings, broker/DB credentials or token. `/health` must report
  status only with sanitized details.
- [ ] API schemas must not include `token_hash` or credential columns; use explicit
  response models, never return ORM rows unprojected.
- [ ] Add `.dockerignore` excluding `.env`, `.env.*` (except `.env.example`), local
  state/token files, `__pycache__` and other local artifacts. Verify `git status` and
  the image build context contain no secret files before commit/deploy.
- [ ] Add a secret-canary test: configure a unique fake password/token, exercise
  startup, enrollment, error and `/health` paths, and assert the canary is absent
  from stdout/stderr, API responses and stored rows.

### [ ] F-08 — Medium: broker TLS and client verification

**Required fix (Rep + Neeskens):**
- [ ] Every MQTT/AMQP client verifies the MagicBox CA and hostname. No
  `tls_insecure_set(True)`, no `ssl.CERT_NONE`, no plaintext fallback to `1883`.
- [ ] Use the `magicbox.local` hostname for certificate validation, not a fixed IP.
- [ ] Do not use the RabbitMQ admin `magicbox` user or `dm-smoke` for the app/worker.
  Provide dedicated least-privilege app/worker users (Neeskens) or document a
  test-only credential with explicit owner acceptance.
- [ ] Keep `mqtt.allow_anonymous = false`, `mqtt.listeners.tcp = none`, and verify
  the listener is `mqtt/ssl:8883` before tests.
- [ ] `ssl_options.verify = verify_none` means no client-certificate authentication;
  this is acceptable for M1 username/password auth only as a documented residual risk
  (see accepted risks), not as a replacement for token/broker authentication.

### [ ] F-09 — Medium: topic isolation and envelope validation

**Required fix (Rep):**
- [ ] Derive identity from the authenticated topic path/credentials, not from a
  trusted `device_id` field in the JSON alone. Reject if the envelope `device_id`
  does not match the topic's `{device_id}` (and if topic and payload types disagree).
- [ ] Accept `enroll` only on the exact `dm/v1/enroll` topic; validate `hardware_uid`
  before constructing any reply topic. Reject wildcard/traversal-like segments.
- [ ] Validate message types, UUID `message_id`, `spec_version`, RFC 3339 `sent_at`
  (informational), strict payload keys and lengths; reject unknown types/extra keys.
- [ ] Never let a device publish into another device's `up/` or into a downlink/reply
  topic; verify with broker ACL tests for the test identities.
- [ ] For disabled devices, reject ingest with `device_disabled` and no state/traffic
  updates; for unknown devices on register/heartbeat, reject cleanly with no side
  effects.

### [ ] F-10 — Medium: API input validation and auth (M1-US-08)

**Required fix (Rep; Neeskens for Kong):**
- [ ] Validate path UUIDs, `status` (`active`/`disabled`), `hardware` enum, `online`
  boolean, pagination (`limit` default/max bounded, `offset >= 0`) and time filters
  (strict RFC 3339, range order). Return 422 RFC 7807 on invalid input.
- [ ] No raw SQL string interpolation; use parameterized ORM/SQLAlchemy queries.
  Never allow arbitrary sort/filter columns from user input.
- [ ] Use explicit response schemas; do not expose ORM internals, `raw_yaml` unless
  intended, or credential fields. Cap page sizes and response payload sizes.
- [ ] Confirm Kong protects all `/api/v1/**` routes with authentication (test 401/403
  without credentials), same-origin CORS with no wildcard, and that `/docs`/`/openapi`
  exposure is intentional. `/health` must remain sanitized.
- [ ] Request body size limits remain in place even though M1 is read-only (defense
  for future PATCH/POST endpoints).

### [ ] F-11 — Medium: fake-device guard and test isolation (M1-US-09)

**Required fix (Rep + Jongbloed/Krol):**
- [ ] Default-deny: fake-device refuses to run unless `--allow-test-broker` is passed
  **and** the broker/vhost/credentials are explicitly non-production. A simple flag
  without a test marker is not enough.
- [ ] The current test broker shares the `/` vhost and `dm.ingest` queue with the
  MagicBox broker. For M1 tests, document this as a temporary test-only exception,
  use only fake test devices/data, and clean them up; move to a dedicated
  `device-manager-test` vhost/user before any real fleet data exists.
- [ ] Store fake-device state/token files with mode `0600`, gitignored, and never
  print the token in CLI output; do not commit state files or `.env.local`.
- [ ] Guard against accidental production enrollment when `magicbox.local` is the
  test broker: require the test credential names/vhost marker or an explicit
  configuration switch, and fail closed if the production enrollment credential is
  detected.

## 5. Must-fix before real devices / production (Gate P)

### [ ] F-05 — High: device token verification and per-device broker auth

The analysis marks `FR-12` "Broker authentication, transport encryption, **device
token verification**, payload size limits and safe YAML parsing" as Must. The M1 plan
defers token verification and per-device broker credentials to M3-US-04. In M1 the
only broker users are fixed test users; a token issued at enrollment has no defined
way to authenticate subsequent MQTT connections or to be verified by the worker.

**Required before real devices:**
- Choose and document the authentication path: for example RabbitMQ per-device
  user/password provisioning with the device token (or an auth backend), or an
  application-level token/signature verified on ingest, combined with per-device
  broker ACLs. Q9 is still open; close it with Neeskens/Cruyff.
- Until then, state explicitly in the M1 acceptance note and scope that M1 is
  **test-broker only**, real devices must not enroll, and FR-12 token verification is
  not complete in M1. Krol/Rep must reconcile the M1 wording with FR-12.

### [ ] F-12 — Low/Medium: token loss and recovery

If the DB commit succeeds and publishing the enrollment reply fails, retrying the
handler finds `already_enrolled` and cannot reissue the token because only its hash
was stored. The device is stuck until an operator resets it. Define the reset/rotate
procedure (M3) before real devices; for M1 tests, document this as an accepted test
limitation and verify the failure path never leaks or logs the token.

`already_enrolled` must not become an enumeration or descriptor-overwrite path:
return a generic rejection, do not mutate, rate-limit/audit enroll attempts, and
include no token/device_id in the rejection. Enumeration of `hardware_uid` is an
accepted low risk only while the enrollment credential is protected and test-only.

## 6. Acceptable risks for M1 (explicit owner acceptance required)

| Risk | Why acceptable for M1 | Condition / mitigation | Owner acceptance |
|------|-----------------------|------------------------|------------------|
| Shared fleet enrollment credential | M1 uses only fake/test devices and test credentials | Isolated test data, no real devices, credential in vault/`0600` env, rotation via vault + deploy documented; no secret in repo/chat | Krol + Cruyff |
| No per-device broker auth / token verification in M1 | Per-device provisioning and verification are M3-US-04 | M1 strictly test-broker only; F-02 and F-03 fixed or isolated; acceptance note says FR-12 not complete | Krol + Cruyff |
| No per-device rate limiting in M1 | Rate limits are M3-US-05 | Test broker only, broker `max_packet_size=65536`, bounded worker prefetch, queue monitored; no production exposure | Krol |
| No token rotation/re-enrollment recovery in M1 | Recovery flow is increment 5/M3 | Already-enrolled returns no token; failure path documented; test credentials only | Krol |
| TLS username/password without mTLS (`verify_none`) | M1 test broker; mTLS is phase 2 | TLS 8883, MagicBox CA, hostname verification on clients, anonymous disabled, LAN-only exposure once F-03 fixed | Cruyff |
| UFW inactive | Known project state; enabling it needs allow rules first | Do not enable UFW without SSH/front-door/OpenBot/8883 rules; fix F-03 host bindings in the meantime | Cruyff |
| `dm-smoke` read access to `dm.ingest` | Operational smoke check only | Monitoring tag, read-only, no app use; rotate/remove when not needed; ensure token never enters queue (F-01) | Neeskens |
| SHA-256 unsalted hash for random token | 256-bit CSPRNG token is not brute-forceable like a password | Token ≥ 256 bits, hash only, constant-time verification; optional HMAC pepper | Suurbier/Rep |

## 7. Verification checklist before handing M1 to QA

- [ ] F-01 binding fix verified: enroll reply/token absent from `dm.ingest`,
  `dm.ingest.dlq`, DB and logs; uplink smoke still works.
- [ ] F-02/F-03/F-05 residual risks documented and accepted; test credentials rotated
  if they were exposed on the LAN; `5672`/`15672` not reachable from the LAN.
- [ ] F-04 unit tests: valid, invalid, duplicate message_id, `already_enrolled`,
  concurrent enroll, token never logged, token hash only at rest, `already_enrolled`
  returns no token and no mutation.
- [ ] F-06 tests: safe parser, duplicate/unknown keys, tags/aliases, YAML 1.2 typing,
  size boundary below/above 16 KiB and 64 KiB, broker max packet alignment,
  validation failure is acked rejected without retry/DLQ loop.
- [ ] F-07 secret-canary test and `.dockerignore` check; no secrets in
  repo/docs/logs/API/error; `/health` sanitized.
- [ ] F-08 TLS test: client verifies CA/hostname; plaintext 1883 refused; anonymous
  refused; app/worker use dedicated least-privilege credentials.
- [ ] F-09 topic tests: spoofed `device_id`/topic mismatch rejected, enroll only on
  exact topic, invalid `hardware_uid` rejected before reply-topic use, disabled device
  rejected.
- [ ] F-10 API tests: bad UUID, invalid filter/enum, out-of-range pagination, invalid
  timestamps, unauthenticated API request blocked by Kong, problem+json sanitized.
- [ ] F-11 fake-device refuses non-test target by default; state file mode 0600 and
  gitignored; no token in CLI output; cleanup performed.

## 8. Notes for Neeskens / Cruyff (infra, report only)

Not app-code changes; this review does not alter the infra repo.

1. Narrow the `dm.ingest` binding (F-01) and keep server replies/tokens out of the
   ingest queue. This is the top blocker for the enrollment integration test.
2. Fix host exposure/permissions (F-03): bind `5672`/`15672` to loopback or restrict
   with firewall, review broad `configure/write/read: ".*"` on MQTT test users, and
   confirm Kong `/rabbitmq` authentication. Keep `8883` reachable on the LAN only for
   devices, with the existing TLS listener.
3. Plan per-device broker credentials and reply-topic isolation (F-02/F-05) for the
   M3 security story; close Q4/Q9 with Krol and Cruyff.
4. Rotate the test MQTT/management credentials if they were usable while `5672` or
   `15672` was exposed to the LAN; no credentials belong in the review or chat.

## 9. Sign-off (design review)

- **Security verdict at design review:** conditional GO for M1 fake-device tests on
  isolated test data after Gate T; **NO-GO** for real-device enrollment/production
  until F-02 and F-05 are resolved or explicitly accepted with scope limits by
  Cruyff/Krol.
- **Next step:** Rep addresses Gate T code items and reports evidence; Neeskens/Cruyff
  address F-01/F-03 infra and confirm the test broker is isolated; Krol reconciles
  FR-12 wording with the M1 scope.

## 10. Post-test closure verification (2026-12-17)

Verified against local commit `ad6824f` (remote `main`), 117 tests passing,
`ruff check .` clean, and the prepared MagicBox broker configuration.

### Gate T closed

| ID | Status | Evidence |
|----|--------|----------|
| F-01 | **Closed** | Infra bindings narrowed to `dm.v1.enroll` and `dm.v1.*.up.#`; old `dm.v1.#` removed by Ansible; worker rejects reply/downlink topics; `test_reply_or_downlink_messages_in_ingest_are_rejected_without_leaking`; live smoke/enrollment confirmed reply does not enter ingest |
| F-03 | **Closed (infra)** | AMQP `5672` and management `15672` bound to `127.0.0.1`; AMQPS `5671` on loopback alias; MQTT `8883` LAN; RabbitMQ users/queues least privilege (`dm-server`, `dm-worker`, restricted `mqtt-subscription-*`); UFW active with required LAN rules |
| F-04 | **Closed** | CSPRNG `secrets.token_urlsafe(32)`; SHA-256 hash only; constant-time verify; token only in accepted ack; `already_enrolled`/duplicate return no token and no mutation; token canary tests in `test_security.py` and `test_registry.py` |
| F-06 | **Closed** | Safe YAML 1.2 loader rejects tags/anchors/aliases/duplicate keys/non-string keys/control chars, caps bytes/nodes/depth; strict schema; 64 KiB envelope + broker limit 131072; size and parser tests in `test_descriptor.py`/`test_envelope.py` |
| F-07 | **Closed** | `SecretStr`, sanitized health/errors, JSON log redaction, fail-closed broker credentials, `.dockerignore` excludes env/secrets, canary tests; no secret files tracked |
| F-08 | **Closed for M1 scope** | Server/worker verify CA and hostname; TLS 8883 only, anonymous refused; dedicated `dm-server` and `dm-worker` users; mTLS remains a documented test-scope residual risk |
| F-09 | **Closed** | Strict envelope/topic/device/channel consistency, exact enroll topic, `hardware_uid` regex, reply/downlink rejection, disabled/unknown device handling; tests in `test_envelope.py`/`test_registry.py`/`test_worker.py` |
| F-11 | **Closed for M1 scope** | Fake-device default-deny, requires `--allow-test-broker` plus test target/credentials, refuses production-looking targets, 0600 state file, token not printed; tests in `test_fake_device.py` |

### Still open before calling M1 security-complete

1. **F-10 (open, API authentication):** input validation, pagination, RFC 7807
   sanitization and error handling are implemented and tested, but the deployed
   Kong app route has **no authentication plugin** and the FastAPI app has no
   auth dependency. Verified live: `GET
   https://magicbox.local/device-manager/api/v1/devices` returned `200` with
   device data without credentials. M1 is read-only and currently contains only
   fake test data, so this can be accepted as a documented M1 test-scope risk,
   but it must be either (a) closed by adding gateway auth (e.g. Kong
   key-auth/basic-auth with the credential in the vault and test clients
   updated, deciding whether `/health` stays public), or (b) explicitly accepted
   by Cruyff/Krol and recorded in the M1 acceptance note, with auth mandatory
   before M2 write/command endpoints or any real device data.
2. **Gate P explicit acceptance:** F-02 (shared `dm-enroll` can read all
   enrollment replies, shared test device can publish any `up/`), F-05 (no
   device-token verification/per-device broker auth in M1), F-12 (no token
   recovery/rotation in M1) remain M3 work. For M1 they are acceptable only with
   explicit Cruyff/Krol acceptance of the **test-broker-only, no real devices**
   scope; this acceptance must be recorded in the M1 acceptance note and must
   remain NO-GO for real-device enrollment.
3. **Hygiene check:** confirm whether the test MQTT/management credentials were
   rotated after the earlier LAN exposure window (F-03); low risk for test-only
   data, but should be confirmed or explicitly waived.

### Security assessment for the user's "M1 finita senza strascichi" request

Code and broker Gate T are effectively closed and the 117-test suite is green.
The two items that prevent an unconditional security sign-off are the missing
API gateway authentication (F-10) and the missing explicit Gate P acceptance
with the test-only scope commitment. If those two are closed or recorded by
the owners, I have no other security blockers for M1 test scope; production
and real-device enrollment remain NO-GO until M3.

