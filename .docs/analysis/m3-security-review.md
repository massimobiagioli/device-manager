# Device Manager — M3 Security Review

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | M3 security review (console access, device identity, hardening, operations) |
| Version | 2.0 |
| Date | 2026-12-18 |
| Author | Suurbier (Security Expert) |
| Recipients | Krol, Rep, Neeskens, Cruyff, Jongbloed |
| Code reviewed | `0c45516` (M3 base), `a77b27a` (hardening), `08963c8` (HTTP Basic removal), current `origin/main` `6ca521b`, plus live service behind Kong |
| Status | **Application controls verified for test-broker/test-lab only; NOT signed off for real devices or v1 production** |

> Change history: v1.0 reviewed the initial M3 Basic-auth implementation; v1.1
> recorded the `a77b27a` hardening; v2.0 records the current zero-login console
> after HTTP Basic was removed per owner directive (`08963c8`) and re-verified
> against the live service on 2026-12-18. The earlier Basic-auth verdict is
> superseded.

## 1. Verdict

The console is now a **single-user, zero-login console** as explicitly required
by the owner. HTTP Basic is removed and banned: there are no `API_AUTH_*`
settings, no Basic credential check, no `401` login challenge and no
`WWW-Authenticate` header. Stale or malformed `Authorization` headers are
ignored; `/`, `/api/v1/**`, `/docs`, `/api/v1/ops/dlq` and `/openapi.json`
return `200` without credentials; `/health` returns `200` with no auth block.

**Security consequence:** operator authentication is absent by product
decision. `F-10` / `M2-SEC-01` (unauthenticated access to read/write API) is
therefore **not closed by app authentication**; the earlier Basic-auth closure
is superseded. The custom CSRF header and same-origin checks stop cross-site
browser writes, not direct LAN clients. This is accepted **only** for the
trusted single-user LAN test lab with no real devices, actuators, telemetry or
production exposure. Before production or any real device, access must be
protected at the edge (IP/MAC allowlist, VPN, reverse-proxy auth or Kong SSO)
or replaced by an in-app SPA login; browser HTTP Basic stays banned. This
production blocker is tracked as **M3-SEC-09** below.

Application controls verified on the current codebase and live service:

- **CSRF / same-origin always active on unsafe methods** (`POST`, `PUT`,
  `PATCH`, `DELETE`): `Origin` must match `Host`/`X-Forwarded-Host`,
  `Sec-Fetch-Site` must be `same-origin`/`none` when present, and the
  `X-Device-Manager-CSRF` header is required. Missing/wrong header returns
  `403 csrf_validation_failed`; cross-origin returns `403
  cross_origin_rejected`; both use RFC 7807 `application/problem+json`.
- **Request body cap**: ASGI middleware enforces the 64 KiB write-body cap for
  declared and chunked/undeclared bodies; oversized chunked request returns
  `413 payload_too_large`.
- **Security headers**: CSP, `nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`; `/docs`/`/redoc`/
  `/openapi.json` omit CSP for Swagger UI assets and are publicly reachable
  while zero-login is active.
- **Device identity**: per-device `device_token` verified on every non-enroll
  uplink (missing/wrong recorded as rejected `unauthorized`), SHA-256 hash only
  at rest, constant-time compare; token rotation returns plaintext once with
  `Cache-Control: no-store`, invalidates the old token immediately, and tokens
  are absent from logs/API/DB. Enrollment rate limits are per hardware UID and
  global; valid-token ingest charging happens after token verification.
- **Operator identity / audit**: `issued_by` and mutation audit actors come from
  the fixed single-user label `operator` or, only when explicitly configured, a
  trusted gateway header; client `X-Operator-Id` is always ignored. Actor is
  logged for command create/retry, device disable/enable, token rotation and
  DLQ requeue. Per-user identity/RBAC is an explicit v1 limitation.
- **Operations**: bounded command dispatch retries (3 attempts, backoff, then
  `failed`, explicit retry with `retry_of_id`; M2-SEC-04 mitigated), DLQ
  inspect/requeue without message bodies and capped batch, rollups/retention,
  dashboards without secrets (datasource password only via env placeholder).

**Evidence checked 2026-12-18:**

- `origin/main` `6ca521b`; targeted suite `tests/test_m3_security_ops.py`,
  `tests/test_security.py`, `tests/test_static_frontend.py`: **22 passed**.
  Full suite recorded in M3 evidence: **218 Python / 113 frontend** tests green,
  ruff/lint/typecheck/build clean.
- Live behind Kong (`https://magicbox.local/device-manager`, 2026-12-18):
  `/health` `200` (`database ok`, `queue ok`, worker alive, no auth block); `GET
  /api/v1/devices` `200` without credentials and no `WWW-Authenticate`; stale
  `Authorization: Basic ...` ignored (`200`); `POST
  /api/v1/ops/dlq/requeue` without CSRF header `403 csrf_validation_failed`;
  with header and `Origin: https://evil.example` `403 cross_origin_rejected`;
  chunked 70 KB POST with header `413 payload_too_large`. Security headers were
  present on all responses. These probes were read-only or rejected before
  business logic, so no test data was created or requeued.
- Live successful same-origin write (`200`), smoke and catalog/device counts
  are recorded in `.docs/m3-test-evidence.md`; live state shows 2 registry
  devices, 3 hardware, 3 firmware and no temporary smoke rows.

**Remaining production blockers (NO-GO until closed or explicitly accepted):**

- **M3-SEC-03 / Gate P (High):** shared `dm-enroll`/`dm-test-device`/`dm-smoke`
  MQTT users, broad topic ACLs, no per-device broker identity and
  server-auth-only TLS. App token verification does not prevent enrollment
  token theft or downlink disclosure. Plan:
  [gate-p-closure-plan.md](gate-p-closure-plan.md).
- **M3-SEC-09 zero-login console/API (High for production, accepted test-lab):**
  no operator authentication; any client on the LAN can call the API. Test-lab
  only under LAN isolation (UFW restricted to `192.168.1.0/24`, no port
  forwarding) and trusted single-user operation; production needs edge
  access control or SPA/SSO login (never Basic).
- **M3-SEC-08 invalid-token flood (Medium):** missing/wrong device tokens skip
  the rate limiter and still write rejected rows for a known device; bounded
  limiter needed before production.
- **M3-SEC-02 shared origin (Medium):** all MagicBox apps share
  `https://magicbox.local`; with zero-login, a same-origin compromised app can
  call Device Manager reads/writes. Accepted only while all apps are trusted
  lab apps; isolate origin/subdomain or gateway before production.
- **M3-SEC-07 PostgreSQL TLS (Low):** Grafana datasource uses `sslmode:
  disable` on host-local Docker network; read-only role verified; TLS needed if
  services are separated.
- QA verdict, Cruyff co-acceptance of zero-login test-lab scope and final v1
  release sign-off remain process gates.

## 2. Current findings and status

| ID | Severity | Status / risk | Required action |
|----|----------|---------------|-----------------|
| M3-SEC-01 | Medium (closed) | **Fixed and live verified:** same-origin `Origin`/`Sec-Fetch-Site` plus required `X-Device-Manager-CSRF` header always active on unsafe methods; console sends it; missing header `403`, cross-origin `403`, same-origin write `200`; tests cover missing/wrong header, cross-site/bodyless mutations and gateway mode. | Keep regression tests and re-verify after gateway/origin changes. |
| M3-SEC-02 | Medium (open, production) | **Open:** all MagicBox apps share `https://magicbox.local`; with zero-login, any same-origin app/page can call the API (no Basic credential needed). Accepted only for trusted lab apps. | Dedicated origin/subdomain or gateway/origin isolation before real devices/production. |
| M3-SEC-03 | High (production) / accepted test-lab | **Gate P open:** shared `dm-enroll` can read all enrollment replies (plaintext tokens); shared `dm-test-device` can write all `up/` and read all `down/`; broad subscription permission; TLS server-auth only; no mTLS. | Implement [gate-p-closure-plan.md](gate-p-closure-plan.md) with per-device MQTT identities/topic ACLs, per-hardware-UID enrollment identity, remove/rotate shared test users, verification matrix and TLS decision. NO-GO for real devices/production. |
| M3-SEC-04 | Low/Medium (closed) | **Fixed and live verified:** ASGI body-limit middleware buffers at most 64 KiB for declared and chunked requests; live 70 KB chunked POST returns `413 payload_too_large`; small chunked replay covered by tests and recorded live `200`. | Keep regression tests and verify gateway limit if Kong adds one. |
| M3-SEC-05 | Low/Medium (partial) | **Partially fixed:** token verification precedes device bucket charging; enrollment per-hardware-UID and global limits; bounded O(1) bucket eviction. Residual invalid-token flood is M3-SEC-08. | Per-device broker ACL (Gate P) and M3-SEC-08 before production. |
| M3-SEC-06 | Low (closed) | **Fixed at app level and deployed:** actor logged for command create/retry, disable/enable, token rotation and DLQ requeue; fixed `operator` label or trusted gateway header; `X-Operator-Id` ignored. Single-user fixed label and no per-user RBAC remain documented v1 limitations. | Per-user/RBAC identity later if required; never trust client-supplied actor headers. |
| M3-SEC-07 | Low (open, production) | **Open low:** Grafana datasource uses `sslmode: disable` inside host-local Docker network; read-only role `dm_grafana_ro` verified; datasource health and 23/23 panel queries recorded. | Use PostgreSQL TLS (`require`/`verify-full`) if Grafana/PostgreSQL leave the host-local network; keep read-only role verified. |
| M3-SEC-08 | Medium (open, production) | **Open:** missing/wrong device tokens bypass the device bucket and, for a known device, still insert rejected/unauthorized message rows without a limit; a broker writer (shared test credential; later a malicious device on its own topic) can grow DB/logs unbounded. | Add a bounded bad-token/per-source or global limiter before DB persistence with a flood regression test; accept only in trusted test lab until fixed. |
| M3-SEC-09 | High (production) / accepted test-lab | **Open by product decision:** console/API has no operator authentication; HTTP Basic removed/banned; all routes return `200` to any client on the LAN, and `X-Device-Manager-CSRF` is public, not a secret. LAN UFW restricts 443 to `192.168.1.0/24` with no port forwarding; trusted single-user lab only. | For production: edge allowlist/VPN/reverse-proxy auth or Kong SSO, or in-app SPA login (never HTTP Basic), or explicit owner risk acceptance recorded in the release decision; no real devices/actuators/production before this is decided. |
| M2-SEC-04 | Medium (mitigated) | Bounded dispatch retries (max 3, backoff) then `failed`; explicit retry only via API with `retry_of_id`; no infinite hot requeue. | Keep tests and monitor DLQ/failed counts. |

Non-blocking notes:

- `/docs`, `/redoc` and `/openapi.json` are publicly reachable while zero-login
  is active and load Swagger assets from an external CDN without CSP; keep LAN
  isolated and consider disabling docs in production.
- `/health` and `/health/ready` are public and expose worker id/heartbeat and
  check status (no secrets); acceptable for probes, restrict at edge if
  stricter exposure is required.
- The CSRF header is a browser cross-site control, not authentication; do not
  describe it as an access control in docs or acceptance.
- Enrollment rate limiting and invalid-token limiting relate to Gate P and
  broker write access; the runbook covers app token and MQTT credential
  rotation. Per-device MQTT revocation remains Gate P work.
- Historical M1/M2 reviews describe the 401/403 gate required at that time; the
  current auth posture is defined by this v2.0 review, ADR-0008 (amended
  2026-12-18) and the current M3 acceptance note.

## 3. Gate conditions and sign-off

### Test-broker/test-lab scope

Test-lab acceptance is valid only with all of the following recorded explicitly
by Krol/Cruyff:

1. **Zero-login risk M3-SEC-09:** trusted single-user LAN only, no real
   devices, actuators, telemetry or production; app has no operator auth and
   production requires edge access control or SPA/SSO login (never Basic).
2. **Gate P M3-SEC-03 remains open:** shared MQTT credentials, broad ACLs,
   server-auth TLS only; NO-GO real devices/production until the Gate P closure
   matrix PASSes.
3. **M3-SEC-02:** shared origin accepted only while all apps are trusted lab
   apps; isolate before real devices/production.
4. **M3-SEC-05/08 and M3-SEC-07:** time-bound test-lab acceptance for the
   invalid-token flood residual and host-local Grafana `sslmode: disable`;
   fixes tracked for production.
5. **M3-SEC-01/04/06 fixed and live verified** (CSRF/Origin `403`, chunked
   `413`, audit actor); keep regression tests.
6. QA PASS/FAIL verdict, Cruyff co-acceptance and final evidence on the
   deployed commit; Grafana provisioning/read-only role and 50-device soak
   results recorded.

### Full M3-US-04 / v1 production sign-off

Required before Security signs M3 complete for production:

- [ ] Apply Gate P per-device broker users/topic permissions and enrollment
  identity; remove/rotate shared test credentials; record verification matrix
  PASS evidence (`gate-p-closure-plan.md`).
- [ ] Decide TLS mode (server-auth with unique per-device credentials minimum;
  mTLS only if tested and documented).
- [ ] Close or explicitly accept **M3-SEC-09** for production with a real access
  control at the edge or SPA/SSO login (never HTTP Basic); record the decision
  and verify it live.
- [ ] Isolate the app origin (M3-SEC-02) or obtain explicit production
  acceptance for the shared-origin model.
- [ ] Fix M3-SEC-08 with a bounded bad-token/global limiter before DB
  persistence and a flood regression test.
- [ ] Decide PostgreSQL TLS (M3-SEC-07) if services leave the host-local
  network; keep the read-only Grafana role verified.
- [ ] Final M3 evidence with deployed commit/build, zero-login/health,
  CSRF/chunked checks, token negative/rotation, Gate P ACL matrix,
  Grafana/soak results, QA verdict and owner sign-off.

| Role | Name | Decision |
|------|------|----------|
| Security | Suurbier | M3 application controls verified for test-broker/test-lab, conditional on explicit acceptance of M3-SEC-09 zero-login LAN risk and the listed time-bound findings. **Gate P and M3-SEC-09/02/08/07 remain open for production: NOT signed for real devices or v1 production.** |
