# Device Manager — M3 Security Review

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M3 security review (dashboards, auth, device identity, operations) |
| Version | 1.0 |
| Date | 2026-12-17 |
| Author | Suurbier (Security Expert) |
| Recipients | Krol, Rep, Neeskens, Cruyff, Jongbloed |
| Code reviewed | `0c45516` (M3 implementation), `eae9736` (deploy wiring), `c807127` (CI image includes dashboards), plus live deployed service behind Kong |
| Status | **Application controls verified for test-broker/test-lab; NOT signed off for real devices or v1 production until Gate P broker isolation is closed** |

## 1. Verdict

M3 fixes the M2 blockers at the application layer and the live deployment now
shows authentication enforced:

- **F-10 / M2-SEC-01 closed in code + live:** unauthenticated `GET /`,
  `/api/v1/devices`, `/api/v1/ops/dlq`, `/docs`, `/redoc`, `/openapi.json`,
  `POST .../commands` and `PATCH .../devices/{id}` all return `401` RFC 7807
  with `WWW-Authenticate: Basic`; wrong credentials return `401`; `/health*`
  stay public; `/health` reports `auth.enabled: true`.
- **M2-SEC-02/05 closed:** `issued_by` comes from the Basic principal and
  ignores spoofed `X-Operator-Id`; security headers and the 64 KiB write-body
  cap are live and tested.
- **Device identity at app layer implemented:** per-device `device_token`
  verified on every non-enroll uplink (missing/wrong rejected `unauthorized`,
  recorded rejected), SHA-256 hash only at rest, constant-time compare;
  rotation returns plaintext once with `Cache-Control: no-store` and
  invalidates the old token; fake-device state is `0600` and token is absent
  from public dicts/logs/API/DB.
- **Abuse/ops controls implemented:** per-device ingest token bucket, bounded
  command dispatch retries with failed transition (M2-SEC-04 mitigated),
  authenticated DLQ inspect/requeue with capped batch and no message bodies,
  explicit command retry with `retry_of_id` audit link.
- **Tests/evidence:** `155` Python tests passed, `ruff check`/`format` clean;
  frontend `9` tests passed, lint/typecheck green; live unauth 401/headers/
  health verified in this review.

**Remaining security position:**

- **Gate P broker isolation is still open (High, blocks M3-US-04 and v1
  production).** Shared `dm-enroll`/`dm-test-device` MQTT credentials still
  allow reading all enrollment replies/tokens and all downlink commands and
  publishing as/on other devices' topics; TLS is server-auth only. App token
  verification does not fix token theft at enrollment or downlink
  confidentiality. The closure plan and verification matrix are in
  [gate-p-closure-plan.md](gate-p-closure-plan.md). Real devices, actuators,
  real telemetry and production remain **NO-GO** until it is applied and
  verified.
- **M3 application hardening items (Medium/Low)** remain for CSRF/cross-app
  origin isolation, chunked body-cap enforcement, rate-limit ordering and
  operator audit. For a single-operator, LAN-only fake-device test lab they can
  be accepted with the M2-style explicit time-bound acceptance, but they should
  be fixed or explicitly accepted before any real device/production use.

## 2. Findings

| ID | Severity | Finding / risk | Required action / status |
|----|----------|----------------|--------------------------|
| M3-SEC-01 | Medium | **CSRF on HTTP Basic authenticated write endpoints.** Browser caches Basic credentials; there is no `Origin`/`Sec-Fetch-Site` check, CSRF token or required custom header. Bodyless `POST /api/v1/ops/dlq/requeue`, `/commands/{id}/retry` and `/devices/{id}/rotate-token` can be triggered by a cross-site HTML form from an authenticated operator browser (IDs for retry/rotate are UUIDs, DLQ requeue needs no ID). `POST commands` JSON and `PATCH` are less exposed via form, but the middleware does not enforce same-origin. | Add same-origin `Origin`/`Sec-Fetch-Site` validation and a custom header or CSRF token for unsafe methods; test cross-site form rejection (Rep). For test-lab fake devices only, can be accepted time-bound with owner sign-off. |
| M3-SEC-02 | Medium | **Shared MagicBox origin weakens app isolation.** All apps are served under `https://magicbox.local/<app>`. A page on another MagicBox app path is same-origin with Device Manager; a same-origin `fetch('/device-manager/api/...')` from such a page can carry the browser's cached Basic credentials for the `/device-manager/` protection space and read the response. An XSS/compromised app on the same origin can act as operator. | Preferred: dedicated origin/subdomain per app or gateway/origin isolation. At minimum document the trusted-origin assumption and ensure all MagicBox apps have strong CSP/auth; record owner acceptance for LAN lab, require isolation before real devices/production. |
| M3-SEC-03 | High (production) / accepted test-lab | **Gate P broker ACLs/device isolation not closed.** Shared `dm-enroll` can read all `dm.v1.enroll.*.reply` (plaintext tokens); shared `dm-test-device` can write `dm.v1.*.up.*` and read `dm.v1.*.down.*`; subscription queues `^mqtt-subscription-.*$`; no per-device RabbitMQ users or mTLS client auth. App-layer token check mitigates impersonation but not enrollment-token theft, downlink confidentiality or topic flooding/DoS. M3-US-04's broker ACL deliverable is not met. | Implement [gate-p-closure-plan.md](gate-p-closure-plan.md) (per-device MQTT users/topic permissions, per-hardware-UID enrollment identity, remove/rotate shared test users, verification matrix). Until PASS evidence is recorded, **NO-GO** for real devices/actuators/production. Test-lab scope needs explicit owner/Krol acceptance. |
| M3-SEC-04 | Low/Medium | **Write-body cap only checks `Content-Length`.** Chunked/streamed request or missing length bypasses middleware cap (`app/security.py`); authenticated client could send oversized JSON/body and consume memory. | Enforce a streaming receive limit in ASGI middleware or at Kong/proxy (`client_max_body_size`); add a chunked-body test. Lab acceptance acceptable until fixed; fix before production. |
| M3-SEC-05 | Low/Medium | **Rate limiter ordering and enrollment flood.** `IngestRateLimiter` runs before device-token verification and is keyed by device ID from the topic, so a broker-writer with the shared test credential can consume another device's bucket (drop its legitimate messages) or rotate fake IDs; enrollment (device_id absent) is not rate-limited, so shared `dm-enroll` can flood enroll/DB. | Per-device broker ACL prevents writing another device's topic (Gate P); add enrollment/credential-level limits and consider limiting per authenticated broker identity; rate limiting memory is capped but prune work is O(n). Track with Gate P/M4. |
| M3-SEC-06 | Low | **Operator action audit gaps.** `rotate-token`, device disable/enable and DLQ requeue log events without an actor; with one shared Basic username (`operator`) audit is a label, not a per-user identity. No per-user RBAC (explicit v1 limitation). | Include authenticated principal in audit logs for all operator mutations; per-user auth/RBAC later. Acceptable for single-operator test-lab; required for production audit. |
| M3-SEC-07 | Low / note | **Grafana datasource `sslmode: disable`** to PostgreSQL over the Docker network; credentials/traffic are unencrypted inside the host network. Datasource password uses env placeholder (no secret committed); read-only DB role is being wired by Neeskens/Cruyff. | Verify read-only role grants after deploy; use TLS (`require`/`verify-full`) if PostgreSQL/Grafana are separated; acceptable lab host-local network. Do not sign off until live provisioning/role verified by infra/QA. |

Non-blocking notes:

- `/docs` and `/redoc` load FastAPI Swagger assets from an external CDN and
  intentionally omit CSP (`_apply_headers` excludes docs; `test_security.py`
  asserts it). They are authenticated now; keep protected and consider local
  assets or disabling docs in production (low supply-chain hardening).
- `hmac.compare_digest` on non-ASCII Basic credentials can raise `TypeError`
  instead of returning `401`; malformed input robustness only, fix in a later
  app change.
- `/health/ready` is public and exposes worker ID/heartbeat and `auth.enabled`
  metadata (no secrets). Acceptable for probes; document if stricter exposure is
  required.
- Enrollment rate limiting and per-device broker revocation are related to
  Gate P; ensure the runbook covers both app token and MQTT credential rotation
  on compromise.

## 3. What is verified good (evidence)

- `app/security.py`: Basic auth constant-time comparison, `SecretStr`, public
  health exact paths, 401 RFC 7807 + `WWW-Authenticate`, fail-closed
  `ENVIRONMENT=production` without `API_AUTH_PASSWORD`, CSP/nosniff/DENY/
  referrer/permissions headers, 64 KiB write check.
- Live probes (2026-12-17): `/`, `/api/v1/devices`, `/api/v1/ops/dlq`, `/docs`,
  `/redoc`, `/openapi.json` -> `401 application/problem+json`;
  `POST .../commands` and `PATCH .../devices/{id}` -> `401` before validation;
  wrong Basic -> `401`; `/health*` -> `200`; headers present; `/health`
  `auth.enabled: true`, DB/queue `ok`, worker `alive: true`. Authenticated
  `200` and full M3 smoke are verified by Neeskens/QA/Cruyff with vault
  credentials (this review did not handle the operator secret).
- `app/registry/tokens.py` + `app/registry/service.py`: 256-bit token, SHA-256
  storage, constant-time verify, token allowed on non-enroll only, rejected on
  enroll, rotation invalidates old immediately, `Cache-Control: no-store`.
- `tests/test_m3_security_ops.py`, `tests/test_security.py`: auth protection,
  spoofed header ignored, missing/wrong token rejected, rotation invalidates
  old, tokens absent from logs/API/DB, rate-limit burst/refill, bounded
  dispatch retries, production fail-closed, headers/413.
- `app/commands/dispatcher.py`: at most
  `COMMAND_DISPATCH_MAX_ATTEMPTS` (default 3), backoff, then `failed` (no
  infinite hot-requeue); retry is explicit only.
- `app/messaging/dlq.py` + `app/api/ops.py`: DLQ summaries exclude bodies;
  requeue capped at `DLQ_REQUEUE_MAX_MESSAGES` (default 100); auth protected.
- `dashboards/**`: no secrets in dashboard JSON/provisioning; password only
  `${DM_DB_READER_PASSWORD}` env placeholder; `test_m3_soak_dashboards.py`
  checks datasource UID/env placeholder/queries.
- No tracked secret/env/key files; `.env.example` placeholders only; `.dockerignore`
  excludes env/node_modules/dist; frontend bundle has no credentials.
- `155` Python tests + ruff clean; `9` frontend tests + lint/typecheck green.
  No application code or infra was changed by this security review.

## 4. Gate conditions and sign-off

### Test-broker/test-lab scope (can close M3 *only* with explicit acceptance)

If M3 is closed for test-broker/test-lab without implementing Gate P now, the
acceptance note must explicitly record all of:

1. M3 app auth/token controls are verified live; `/health*` public exception.
2. Gate P remains open: shared `dm-enroll`/`dm-test-device`, broad topic ACLs,
   server-auth TLS only; **no real devices, real actuators, real telemetry or
   production**; NO-GO until [gate-p-closure-plan.md](gate-p-closure-plan.md)
   closure criteria PASS.
3. M3-SEC-01 (CSRF) and M3-SEC-02 (shared origin) accepted only for trusted
   single-operator LAN lab; fix or isolate origin before production.
4. M3-SEC-04/05/06/07 accepted as time-bound lab risks; fixes tracked for
   M4/production.
5. Grafana live provisioning/read-only role and 50-device soak/Grafana
   verification completed by owners/QA as required by M3-US-02/US-07; this
   security review covers security controls, not functional dashboard/soak
   acceptance.
6. Time-bound expiry: before first real device or production exposure;
   Cruyff's M2 condition "gateway auth verified 401/403 before M3 deploy" is
   now satisfied by live probes (app-level equivalent; authenticated 200 to be
   confirmed by owner/QA with vault credentials).

### Full M3-US-04 / v1 production sign-off (preferred, no loose ends)

Required before Security signs M3 complete for production:

- [ ] Apply Gate P per-device broker users/topic permissions and enrollment
  identity; remove/rotate shared test credentials; record verification matrix
  PASS evidence (`gate-p-closure-plan.md`).
- [ ] Decide TLS mode (server-auth with unique per-device creds minimum; mTLS
  only if tested) and record it.
- [ ] Fix or explicitly accept M3-SEC-01/02 cross-site/cross-origin risks;
  enforce origin/CSRF protection and isolate app origin before production.
- [ ] Enforce body cap for chunked requests (gateway or ASGI stream) and
  include operator principal in mutation audit logs.
- [ ] Verify Grafana read-only DB role/live dashboards; no secrets; consider
  PostgreSQL TLS.
- [ ] Final M3 evidence with deployed commit, live 401/200 verification, token
  negative/rotation, Gate P ACL matrix, Grafana/soak results and owner sign-off.

| Role | Name | Decision |
|------|------|----------|
| Security | Suurbier | M3 application controls verified; **Gate P broker isolation open (High)**. Not signed for real devices/production. Test-lab-only acceptance possible only with the explicit conditions above recorded by Krol/Cruyff. |
