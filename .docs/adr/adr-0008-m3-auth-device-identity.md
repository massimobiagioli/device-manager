# ADR-0008 — Console authentication ban (no HTTP Basic) and per-device token verification

| Field | Value |
|-------|-------|
| Date | 2026-12-17 (amended 2026-12-18) |
| Deciders | Rep (Lead Dev), Rijsbergen (UI/UX), Neeskens (DevOps), Krol (Analyst), Suurbier (Security), Cruyff (Owner) |
| Status | Accepted (amended 2026-12-18: HTTP Basic banned) |

## Context

M2 introduced write endpoints while the API had no operator authentication
(M2-SEC-01/F-10), so M3 initially added HTTP Basic authentication. The sole
user/owner rejected the browser's native Basic login dialog as unacceptable,
and the UI/UX directive bans browser Basic auth for device-manager. Device
ingest still requires per-device token verification and rotation.

## Decision

1. **HTTP Basic authentication is removed and banned for the console** — not
   merely disabled or opt-in. The app has no `API_AUTH_*` settings, no Basic
   credential check, no `401` login challenge and no `WWW-Authenticate` header.
   Old `API_AUTH_*` env left in Portainer is ignored. The single-user console,
   `/docs`, `/api/v1/**` and `/ops/**` are served directly on the LAN behind
   Kong/UFW.
2. **CSRF and same-origin protection is always enforced** on state-changing
   requests (`POST`/`PUT`/`PATCH`/`DELETE`): `X-Device-Manager-CSRF: 1`
   (configurable via `CSRF_HEADER_NAME`/`CSRF_HEADER_VALUE`) plus same-origin
   `Origin`/`Sec-Fetch-Site`; failures return `403 csrf_validation_failed` /
   `cross_origin_rejected`. The console sends the header automatically; API
   clients must send it on every write.
3. **Audit identity:** `issued_by` defaults to the fixed `operator` label;
   `X-Operator-Id` is always ignored. A gateway-overwritten
   `AUTHENTICATED_OPERATOR_HEADER` may supply an actor only for future trusted
   gateway SSO configuration.
4. **Per-device token verification/rotation remains mandatory:** non-enroll
   uplinks carry `device_token`; with `REQUIRE_DEVICE_TOKEN=true` the worker
   verifies the SHA-256 hash in constant time for register, heartbeat, channel
   data, ack and result. `POST /api/v1/devices/{id}/rotate-token` returns the
   new token once (`Cache-Control: no-store`), stores only its hash and
   invalidates the old token immediately.
5. **Future operator authentication**, if ever required, must be an in-app
   branded accessible login screen (SPA) or Kong SSO — never browser Basic.

## Alternatives

- HTTP Basic auth: rejected by the owner and banned by UI/UX; native dialog is
  not an acceptable product experience.
- SPA login screen / Kong SSO now: not needed for the current sole LAN user;
  allowed for future if the perimeter changes or real devices are enabled.
- No CSRF/Origin checks: rejected; protections stay active even without login
  so a malicious page in the operator's browser cannot issue writes.

## Consequences

- The single-user console is unauthenticated on the LAN behind Kong/UFW (owner
  explicit decision); `/health` has no auth block. M2-SEC-01/F-10 is accepted
  as a single-user LAN risk for test-lab only; Suurbier/Krol update security
  review and acceptance notes, and production/real devices remain NO-GO until
  Gate P and the other M3 security items are closed.
- No credentials are embedded in the frontend bundle; no Basic env is needed.
- Per-user RBAC remains out of v1 scope; Gate P broker ACLs/mTLS and
  M3-SEC-08/02/07 are unchanged and independent.
