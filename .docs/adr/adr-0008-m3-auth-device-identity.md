# ADR-0008 — API Basic authentication and per-device token verification

| Field | Value |
|-------|-------|
| Date | 2026-12-17 |
| Deciders | Rep (Lead Dev), Neeskens (DevOps), Krol (Software Analyst), Suurbier (Security), Cruyff (Owner) |
| Status | Accepted |

## Context

M2 introduced command/write endpoints while the API had no authentication
(M2-SEC-01/F-10) and no device-token verification on ingest (Gate P). The M2
acceptance note requires authentication before any M3 deploy or real device and
requires device-token verification/rotation as part of M3-US-04. Gateway Kong
authentication was recommended; an equivalent app-level mechanism is allowed.

## Decision

1. The app implements optional HTTP Basic authentication (`API_AUTH_USERNAME`,
   `API_AUTH_PASSWORD` from the vault). When `API_AUTH_PASSWORD` is set, all
   paths except `/health`, `/health/live` and `/health/ready` require valid
   credentials (`401 unauthorized`, `WWW-Authenticate: Basic`). In
   `ENVIRONMENT=production` the app refuses to start without a password.
2. The authenticated Basic username becomes `issued_by`; `X-Operator-Id` is
   always ignored. The configurable `AUTHENTICATED_OPERATOR_HEADER` remains for a
   gateway that strips/overwrites an identity header, used only when Basic auth
   is disabled.
3. Non-enroll uplinks carry an optional `device_token` field; with
   `REQUIRE_DEVICE_TOKEN=true` (default) the worker verifies it against the
   stored SHA-256 hash for register, heartbeat, channel data, command ack and
   command result. Missing/wrong tokens are rejected with `unauthorized` and
   recorded as rejected without updating contact.
4. Operators rotate a token with `POST /api/v1/devices/{id}/rotate-token`; the
   new plaintext token is returned once with `Cache-Control: no-store`, only its
   hash is stored, `rotated_at` is set, and the old token is invalid immediately.

## Alternatives

- Kong key-auth/basic-auth only: stronger separation but requires infra changes
  and still needs the app to derive the audit issuer; compatible and can be
  layered in front of the app.
- Per-device mTLS/dynamic broker users: deferred Gate P hardening (infra).

## Consequences

- M3 can be deployed authenticated without frontend bundle secrets (browser
  Basic prompt; same-origin fetch sends credentials after login). Operators must
  set `API_AUTH_PASSWORD` in the Portainer stack environment from the vault.
- Single shared operator credential is a label, not per-user RBAC; per-user auth
  and per-device broker ACLs remain future hardening. Real devices stay NO-GO
  until Gate P broker isolation/mTLS is closed and signed off.

## Addendum 2026-12-18 — single-user console without login

The owner rejected the browser Basic authentication prompt for the sole-user
console. To keep the console immediately usable without manual changes:

- HTTP Basic is now opt-in. `API_AUTH_ENABLED` defaults to `false`; when false
  the console/API/docs/ops are open on the LAN behind Kong, `/health` reports
  `auth.enabled: false`, no `WWW-Authenticate` challenge is sent, and a stale
  `API_AUTH_PASSWORD` in existing Portainer env is ignored.
- When `API_AUTH_ENABLED=true`, the existing Basic behavior applies (`401` +
  `WWW-Authenticate`, CSRF required on unsafe methods) and `API_AUTH_PASSWORD`
  is mandatory at startup even outside production. Production no longer fails
  closed merely because login is disabled.
- Device token verification/rotation (`REQUIRE_DEVICE_TOKEN=true`), security
  headers, body caps, rate limits and audit logging remain unchanged. Gate P,
  M3-SEC-08/02/07 and the NO-GO for real devices/production are unaffected.
