# Device Manager — M3 Security Review

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M3 security review (dashboards, auth, device identity, operations) |
| Version | 1.1 |
| Date | 2026-12-17 |
| Author | Suurbier (Security Expert) |
| Recipients | Krol, Rep, Neeskens, Cruyff, Jongbloed |
| Code reviewed | `0c45516` (M3 implementation), `eae9736` (deploy wiring), `c807127` (CI image includes dashboards), `a77b27a` (local post-review hardening; not yet deployed), plus live deployed service behind Kong (`fb5e02d`) |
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
- **Tests/evidence:** `155` Python tests passed and live unauth 401/headers/
  health verified for `fb5e02d`; post-review local hardening `a77b27a` has
  `161` Python tests and `10` frontend tests green with lint/typecheck/ruff
  clean (section 3b). Authenticated live checks for `a77b27a` remain pending
  its push/deploy.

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
- **M3 application hardening items:** CSRF (M3-SEC-01), streamed body cap
  (M3-SEC-04), operator audit (M3-SEC-06) and non-ASCII Basic handling are fixed
  in `a77b27a`, deployed and live verified (CSRF 403/200, chunked 413/small 200;
  HTTP Basic later removed per owner directive); rate-limit ordering/enrollment
  is partially fixed (M3-SEC-05) but **M3-SEC-08 invalid-token flood bypass
  remains open** (Medium). Origin isolation (M3-SEC-02) and PostgreSQL TLS
  (M3-SEC-07) remain infra/production items. Test-lab acceptance is possible
  with explicit time-bound conditions; production is NO-GO until Gate P and
  these production items close.

## 2. Findings (original review snapshot before hardening)

The rows below record the findings as reviewed on 2026-12-17; see section 3b
and the closure checklist for the current fixed/open status.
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
- `hmac.compare_digest` on non-ASCII Basic credentials could raise `TypeError`
  instead of returning `401`; fixed in `a77b27a` by UTF-8 byte comparison and
  tested.
- `/health/ready` is public and exposes worker ID/heartbeat and `auth.enabled`
  metadata (no secrets). Acceptable for probes; document if stricter exposure is
  required.
- Enrollment rate limiting is implemented in `a77b27a`; invalid-token flood
  limiting (M3-SEC-08) and per-device broker revocation remain related to Gate
  P; ensure the runbook covers both app token and MQTT credential rotation on
  compromise.

## 3. What is verified good (evidence as of the original review snapshot)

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

## 3b. Post-review hardening verification (commit `a77b27a`, deployed)

Rep/Cruyff added the hardening commit `a77b27a` after this review; it was
subsequently pushed and deployed (current live bundle `index-CAEaRSed.js`,
`/health` 200). The suite at hardening time was 161 Python tests, ruff
check/format clean, 10 frontend tests green; the current suite is 218 Python /
113 frontend tests. Live 2026-12-18 verification confirmed CSRF missing-header
403 and cross-origin 403, same-origin write 200, chunked 70 KB POST 413 and
small chunked POST 200, and no HTTP Basic challenge.

| Finding | Status after `a77b27a` |
|---------|------------------------|
| M3-SEC-01 CSRF | **Fixed at app level and live verified 2026-12-18** (`app/security.py`): same-origin `Origin`/`Sec-Fetch-Site` checks plus `X-Device-Manager-CSRF: 1` on POST/PUT/PATCH/DELETE on unsafe methods (always active after Basic removal); console sends it (`frontend/src/api.ts`); 403 RFC 7807 codes `csrf_validation_failed`/`cross_origin_rejected`; live missing header 403, cross-origin 403, same-origin write 200; tests cover cross-site, missing/wrong header, bodyless mutations and gateway mode. |
| M3-SEC-02 origin isolation | **Open (infra / production).** Still all MagicBox apps share `https://magicbox.local`; accepted only for trusted test lab in Krol's M3 acceptance note; dedicated origin/isolation remains required before production. |
| M3-SEC-03 Gate P | **Open (High, production).** F-03 rotated the six test broker/management users and M3 evidence records live reconnect/smoke success; shared `dm-enroll`/`dm-test-device`/`dm-smoke` users and broad topic ACLs still exist for the test broker. App-layer tokens do not close enrollment-token theft/downlink confidentiality. Real devices/production remain **NO-GO**; implement [gate-p-closure-plan.md](gate-p-closure-plan.md). |
| M3-SEC-04 body cap | **Fixed at app level and live verified 2026-12-18** (`RequestBodyLimitMiddleware`): buffers at most `MAX_REQUEST_BODY_BYTES` for chunked/undeclared and declared bodies before replaying; 413 RFC 7807; live chunked 70 KB POST returned 413 `payload_too_large`, small chunked POST returned 200; tests cover oversized chunked (413) and small chunked replay. |
| M3-SEC-05 rate-limit ordering/enrollment | **Partially fixed:** token verification now happens before charging the device bucket (invalid tokens do not drain a victim's quota); enrollment has per-hardware-UID and global buckets; bucket memory uses bounded O(1) LRU eviction. **Residual M3-SEC-08 below.** |
| M3-SEC-08 (new, Medium) | **Invalid/missing-token flood bypasses rate limiting.** `IngestWorker.handle_message` charges the device bucket only when `_token_authentic()` is true; otherwise it proceeds to the handler. For a known device, handlers still write a `rejected`/`unauthorized` `messages` row for every missing/wrong-token uplink, with no rate limit. A holder of broker write access (currently shared `dm-test-device`; after Gate P any malicious device on its own topic) can flood invalid-token messages and grow DB/logs/queue unbounded. Fix: add a separate bounded per-device/per-source (or global) limiter charged only for unauthenticated/invalid-token messages before DB persistence, while preserving token enforcement; add a flood regression test. Until fixed, accept only in trusted test lab and track for production. |
| M3-SEC-06 operator audit | **Fixed at app level:** authenticated/gateway actor logged on `command_created`, `command_retry_created`, `device_disabled`/`device_enabled`, `device_token_rotated`, `dlq_requeued`/`dlq_requeue_failed`; tests assert actors in Basic and gateway modes. Single shared operator remains a documented v1/RBAC limitation. |
| M3-SEC-07 Grafana/PostgreSQL TLS | **Open (low, production).** Live Grafana read-only role `dm_grafana_ro`, datasource health and 23/23 panel queries are recorded by Neeskens/Cruyff/Krol; `sslmode: disable` remains accepted on host-local Docker network until separated; keep read-only role verified. |
| Non-ASCII Basic robustness | **Fixed in `a77b27a`:** invalid/non-ASCII Basic credentials returned 401 instead of raising; HTTP Basic was later removed per owner directive, and `sanitize_principal` remains. |

Live verification note: in this review I re-checked deployed `fb5e02d`
health/auth/401/headers (`/health` 200; protected paths 401; `/health*` 200).
After the later no-Basic deployment, live 2026-12-18 checks confirmed no
`WWW-Authenticate` challenge, CSRF missing-header/cross-origin 403 and
same-origin 200, chunked 70 KB POST 413 and small chunked 200; app-layer
rate-limit/audit tests pass in the deployed image. Production sign-off still
requires Gate P, origin isolation and final evidence/QA steps.

## 4. Gate conditions and sign-off

### Test-broker/test-lab scope (can close M3 *only* with explicit acceptance)

If M3 is closed for test-broker/test-lab without implementing Gate P now, the
acceptance note must explicitly record all of:

1. M3 app auth/token controls are verified live; `/health*` public exception.
2. Gate P remains open: shared `dm-enroll`/`dm-test-device`, broad topic ACLs,
   server-auth TLS only; **no real devices, real actuators, real telemetry or
   production**; NO-GO until [gate-p-closure-plan.md](gate-p-closure-plan.md)
   closure criteria PASS.
3. M3-SEC-02 (shared origin) accepted only for trusted single-operator LAN
   lab; M3-SEC-01/04/06 fixes are deployed and live verified; isolate origin
   before production.
4. M3-SEC-05 residual and M3-SEC-08 (invalid-token flood) plus M3-SEC-07
   accepted as time-bound lab risks; fixes tracked for production.
5. Grafana live provisioning/read-only role and 50-device soak/Grafana
   verification completed by owners/QA as required by M3-US-02/US-07; this
   security review covers security controls, not functional dashboard/soak
   acceptance.
6. Time-bound expiry: before first real device or production exposure;
   console access is now zero-login per owner directive (no HTTP Basic; live
   `/`, `/api/v1/**`, `/docs` return 200 without `WWW-Authenticate`; `/health`
   200), with explicit production risk acceptance or edge allowlist required.

### Full M3-US-04 / v1 production sign-off (preferred, no loose ends)

Required before Security signs M3 complete for production:

- [ ] Apply Gate P per-device broker users/topic permissions and enrollment
  identity; remove/rotate shared test credentials; record verification matrix
  PASS evidence (`gate-p-closure-plan.md`).
- [ ] Decide TLS mode (server-auth with unique per-device creds minimum; mTLS
  only if tested) and record it.
- [x] Deploy and live-verify `a77b27a` (CSRF header/same-origin, streamed 413,
  audit actors) — live verified 2026-12-18; isolate app origin (M3-SEC-02) or
  obtain production acceptance remains open below.
- [ ] Fix M3-SEC-08: add bounded invalid/missing-token limiter before DB
  persistence and a flood regression test.
- [ ] Verify Grafana read-only DB role/live dashboards (recorded done) and
  decide PostgreSQL TLS before splitting services.
- [ ] Final M3 evidence with deployed commit, live zero-login/health
  verification, CSRF/chunked checks, token negative/rotation, Gate P ACL matrix,
  Grafana/soak results and owner sign-off.

| Role | Name | Decision |
|------|------|----------|
| Security | Suurbier | M3 application controls verified; **Gate P broker isolation open (High)**. Not signed for real devices/production. Test-lab-only acceptance possible only with the explicit conditions above recorded by Krol/Cruyff. |
