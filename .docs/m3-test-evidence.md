# M3 test evidence and traceability

Local verification (SQLite + in-memory broker/queue; 2026-12-17):

- **214 Python tests passing**; `ruff check .` and `ruff format --check .` clean.
- **84 frontend tests passing** in 10 files; `npm run lint`, `npm run typecheck`,
  `npm run build` and `VITE_BASE_PATH=/device-manager/ npm run build` green with lockfile/`npm ci`.
- Synthetic benchmark (`.docs/analysis/performance-report.md`): 1000 messages,
  SQLite/in-memory, throughput 455.9 msg/s, p50 1.871 ms / p95 2.977 ms,
  duplicate same `message_id` -> 1 row, rollup queries 6-87 ms on 8760 rows.

| Story | Implementation | Automated evidence |
|-------|----------------|--------------------|
| M3-US-01 rollups/retention | `app/stats/service.py`, worker periodic jobs, migration `0003_m3_ops` | `test_m3_stats.py`: seeded day/month/year sums equal raw counts (2024/2025/2026), idempotent recompute, default 2-hour lookback, rejected excluded, fleet sample counts/DLQ/rejected, hourly fleet rollup aggregation, retention pruning cutoffs; `test_migrations.py` asserts new columns/indexes and idempotent upgrade |
| M3-US-02 Grafana dashboards | `dashboards/*.json`, `dashboards/provisioning/**`, `dashboards/README.md` | `test_m3_soak_dashboards.py`: required panels per dashboard, datasource uid, provisioned datasource password only via env placeholder, folder provider file type, messages long-range queries use `message_rollup_hourly`, overview uses fleet samples/rollups/DLQ/rejected; two fleet aggregation queries fixed for PostgreSQL in `a23dfd1` (infra copy `f8df6cf`) |
| M3-US-03 logs/health/visibility | `/health`, `/health/live`, `/health/ready`, worker heartbeat, structured log events, runbook | `test_m3_security_ops.py`: health endpoints/ready; `test_worker.py`/M1 tests structured logs; `test_m3_stats.py` rejected/DLQ fields; runbook queries documented |
| M3-US-04 auth/device identity/token rotation | HTTP Basic removed/banned; CSRF/same-origin always active; token field/auth in registry/channels/commands, rotate-token API, fake-device token, `operations-runbook` | `test_m3_security_ops.py`: console/API/docs/ops return 200 without `WWW-Authenticate`/401 and ignore old Authorization headers; production starts without login; CSRF rejects missing/wrong/cross-origin/cross-site writes with 403 and accepts same-origin; `issued_by` defaults to `operator` ignoring `X-Operator-Id`; missing/wrong token rejected `unauthorized`; rotation returns new token once `no-store`, old token invalid, new accepted, tokens absent from logs; `test_envelope.py` updated envelope parsing |
| M3-US-05 guardrails/rate limits | existing size/schema/parser limits, `app/security.py` headers/body cap, `IngestRateLimiter`, bounded prefetch, env docs | `test_m3_security_ops.py`: burst 3 at rate 1/burst 2 drops third (`rate_limited` log, only 2 rows), refill after 1 s accepts; existing oversized/malformed tests; `test_security.py` headers/413 |
| M3-US-06 DLQ/retry | `app/messaging/dlq.py`, `app/api/ops.py`, `retry_command`/API/`retry_of_id`/migration, dispatcher bounded failure, frontend retry button/API test | `test_m3_security_ops.py`: DLQ inspect depth/messages + requeue decrements; explicit retry creates new id with `retry_of_id`, enqueues, 409 for pending, 404 missing; dispatcher fails after 3 bounded attempts (2 nacks, 1 ack, status failed); frontend `api.test.ts` retry POST URL |
| M3-US-07 performance/soak | `app/fake_device/soak.py`, CLI `soak`, `scripts/performance_benchmark.py`, `.docs/analysis/performance-report.md` | `test_m3_soak_dashboards.py`: 2 fake devices, 2 ticks deterministic seed -> 4 heartbeats + 4 channel messages, no rejected/duplicates; benchmark output recorded in report; gaps stated |
| M3-US-08 metrics/alerts | Deferred (Could); ADR-0004 status Accepted for rollups/no Prometheus; documented in M3 notes/runbook | Decision recorded; no Prometheus added; not required for M3 Must |
| M3-US-09 release readiness | README, `.docs/operations-runbook.md`, `.docs/m3-technical-notes.md`, ADR-0008/0009 registry, env docs | Docs complete; deploy/CI/QA/security sign-off pending owners (Neeskens/Cruyff/Suurbier/Jongbloed) |

## M3 exit-criteria status

| Criterion | Status | Evidence |
|-----------|--------|----------|
| Seeded data yields correct dashboard numbers | PASS (automated + live): host Grafana refreshed, 23/23 live panel queries pass against the provisioned datasource; 2 fleet panels fixed in `a23dfd1`/`f8df6cf`; resources reconciled with no duplicates | `test_m3_stats.py`, `test_m3_soak_dashboards.py`, live Grafana checks below |
| Dashboards provisioned by deploy | PASS: observability deploy provisioned folder `Device Manager`, 3 dashboards and read-only datasource `device-manager-postgres` (health OK) | magicbox `f8df6cf`, `dashboards/`, live checks below |
| TLS + ACL + token + rate/size limits verified | CSRF/Origin always active, token enforcement/rotation, rate/size limits PASS automated (old token rejected, new accepted); HTTP Basic removed/banned per owner/UI-UX directive; per-device broker ACL/mTLS (Gate P) remains OPEN | `test_m3_security_ops.py`, `test_security.py`, live checks below |
| Soak at agreed fleet size | PASS live test-lab: 50 fake devices enrolled/online, 450 messages accepted, 0 errors in ~19 s; local synthetic benchmark PASS | live soak below, `.docs/analysis/performance-report.md` |
| Security and QA sign-off recorded | Partial: Suurbier M3 security review delivered (application controls verified; Gate P open, no production sign-off); Krol test-lab acceptance v1.0. Pending Jongbloed M3 QA verdict and Cruyff co-acceptance | `.docs/analysis/m3-security-review.md`, `.docs/analysis/m3-acceptance-note.md`, `.docs/analysis/m1-m3-closure-checklist.md` |

## M3 deployment and live verification (2026-12-17)

> Historical snapshot of the earlier Basic-auth build; superseded by the HTTP
> Basic removal and live verification section at the end of this file.

Deployed through Jenkins and Portainer behind Kong at
`https://magicbox.local/device-manager`:

- **Git/CI/CD**: device-manager code `0c45516` plus deploy/CI fixes `eae9736`,
  `c807127`, `a23dfd1` and docs/evidence `fb5e02d` on `origin/main`; Jenkins
  build #19 FAILURE (CI image lacked `dashboards/`, fixed by copying
  dashboards into the `ci` stage), builds #20 SUCCESS (`c807127`), #21
  SUCCESS (`a23dfd1`) and #22 SUCCESS (`fb5e02d`). Deployed image
  `magicbox.local:5000/device-manager:fb5e02d7b5a3`; app and worker healthy;
  migration `0003_m3_ops` applied (columns `retry_of_id`, `dispatch_attempts`,
  `rejected_count`; indexes present).
- **Portainer environment** (from vault, no secrets in repo/docs):
  `API_AUTH_USERNAME=operator`, `API_AUTH_PASSWORD` (vault key
  `vault_device_manager_api_password`), `REQUIRE_DEVICE_TOKEN=true`, plus M3
  tuning defaults (rate, rollup, retention, dispatch attempts/backoff, DLQ
  requeue limit) wired in `deploy/stack.yml`.
- **Live auth/health**: public `/health` -> 200 with database/queue `ok`,
  worker `alive:true`, `auth.enabled:true`; `/health/live` and `/health/ready`
  -> 200; unauthenticated `/`, `/api/v1/devices`, `/docs`, `/openapi.json`,
  `/api/v1/ops/dlq` -> 401 RFC 7807 with `WWW-Authenticate: Basic realm="Device
  Manager"` and CSP/nosniff/frame-deny/referrer-policy headers; authenticated
  requests -> 200; console still `<html lang="it">`.
- **Device identity/token live flow**: `fake-m3-e2e-001` enrolled and saved its
  device token; authenticated `set_relay` -> 202 -> MQTT -> `succeeded`
  (`issued_by: operator`, result `{"ok": true}`); `POST .../rotate-token` ->
  200, `Cache-Control: no-store`, token returned once; uplink with the old
  token recorded `rejected` (`unauthorized`), uplink with the rotated token
  recorded `ok`.
- **DLQ/retry live**: `GET /api/v1/ops/dlq` -> 200 `{depth:0}`;
  `POST /api/v1/ops/dlq/requeue` -> 200 `{requeued:0}`; a command answered
  `failed` by the fake-device -> `POST /api/v1/commands/{id}/retry` -> 202 new
  `command_id` with `retry_of_id` linking the failed command.
- **Live 50-device soak**: fake-device `soak --device-count 50 --interval 1
  --duration 10 --seed 42` enrolled 50 devices, all visible/online through the
  API, 450 messages recorded `ok`, 0 errors, ~19 s duration. Test records
  (`fake-m3-e2e-001` and 50 soak devices, messages, commands, credentials,
  robotfiles, state, rollups) were removed after verification; only fixtures
  `fake-deploy-001` and `fake-m2-rep-001` remain.
- **Grafana**: read-only PostgreSQL role `dm_grafana_ro` created with
  `SELECT`-only grants and `default_transaction_read_only=on` (write attempt
  denied `ReadOnlySqlTransaction`); password generated and stored only in the
  vault (`vault_device_manager_grafana_reader_password`), no secret in
  repo/dashboards. Observability stack provisioned datasource
  `device-manager-postgres` via `DM_DB_*` env (health 200 `Database Connection
  OK`), folder `Device Manager` and dashboards `dm-overview`, `dm-messages`,
  `dm-commands`. Rollup worker produced `message_rollup_hourly` (6 rows),
  `fleet_samples_minute` (6) and `fleet_rollup_hourly` (1); live Grafana query
  checks passed 21/23 panels before the host refresh. The two fleet panels had
  failed on old host SQL (`GROUP BY 1` without aggregate); fixed in
  `dashboards/overview.json` (`a23dfd1` + magicbox copy `f8df6cf`). The root
  `stacks` deploy refreshed `/opt/magicbox/stacks/observability/grafana-dashboards/overview.json`
  (20:01 UTC, matches repo); live verification now passes **23/23** SQL panels
  (`dm-overview` 11/11, `dm-messages` 6/6, `dm-commands` 6/6). Re-checked live
  resources: one provisioned datasource `device-manager-postgres` (uid, health
  200 `Database Connection OK`) plus Loki, one folder `Device Manager`, three
  dashboards (`dm-overview`, `dm-messages`, `dm-commands`), no leftover
  API-created duplicates; read-only role write still rejected.
- **Infra repo**: magicbox commit `f8df6cf` adds Grafana datasource/provider/
  dashboard files, env wiring, shared `postgresql_default` network for Grafana,
  vault example and manual/PDF updates; `make check` green. MagicBox runtime
  DataSource is healthy and dashboards are provisioned.
- **Logs visibility (M3-US-03)**: Loki via Grafana datasource proxy returns
  recent container logs for both `device-manager` and `device-manager-worker`
  (10 and 6 streams, >=100 entries in the last hour, `detected_level` and
  `service_name` labels present), confirming Alloy collection from the deployed
  stack.
- **Credential rotation F-03 (2026-12-17)**: rotated the six test broker and
  management users (`magicbox`, `dm-enroll`, `dm-test-device`, `dm-smoke`,
  `dm-server`, `dm-worker`) to fresh random passwords. Secrets were stored only
  in the encrypted Ansible vault (`inventory/group_vars/magicbox/vault.yml`),
  Portainer stack environments (RabbitMQ default password; Device Manager
  Queue/MQTT passwords) and 0600 local test env files; live RabbitMQ users were
  updated preserving tags and ACLs. Verified old management password -> 401,
  wrong MQTT password -> CONNACK 4 (`bad username or password`), all five new
  MQTT identities connect over TLS, API `/health` 200 (`auth.enabled:true`,
  worker alive), unauthenticated 401 / authenticated 200, both queues have 1
  durable consumer, and a fresh fake device `credrot-002` enrolled then
  `set_relay` reached `succeeded` with `issued_by: operator`. Test device
  records removed; no secret values in docs or chat.
- **Live state/cleanup**: `origin/main` = `fb5e02d`, deployed image
  `magicbox.local:5000/device-manager:fb5e02d7b5a3`, Jenkins #22 SUCCESS,
  migration `0003_m3_ops`, only fixture devices `fake-deploy-001` (active) and
  `fake-m2-rep-001` (disabled) remain, no soak/test devices or temp state files;
  live security headers/401 and oversized 64 KiB body -> 413
  `payload_too_large` re-checked; docs commit contains no app-code changes
  (concurrent Rep app-code edits were left uncommitted).

## Open items before v1 release

- Jongbloed M3 QA PASS/FAIL verdict against the deployed commit (record in
  `.docs/m3-test-evidence.md`).
- Cruyff M3 test-lab co-acceptance and final plan/evidence/release-note
  alignment (see `.docs/analysis/m1-m3-closure-checklist.md`).
- Security review is delivered in `.docs/analysis/m3-security-review.md`;
  production hardening findings M3-SEC-01/02/04/05/06/07 and Gate P
  broker-isolation/mTLS remain tracked for real devices/production.
- Real devices/actuators/production remain NO-GO until Gate P and owner
  sign-off; M3 test-lab scope only until then.


## Post-review hardening (M3-SEC-01/04/05/06, 2026-12-17)

Implemented in Rep's local hardening commit after Suurbier's M3 review / Krol's
closure checklist:

- **M3-SEC-01 CSRF:** `app/security.py` enforces same-origin
  `Origin`/`Sec-Fetch-Site` and `X-Device-Manager-CSRF: 1` on `POST`/`PUT`/
  `PATCH`/`DELETE` whenever app Basic auth or a trusted gateway identity header
  is configured (`403` RFC 7807 `csrf_validation_failed`/
  `cross_origin_rejected`). Frontend `request()` adds the header and
  `credentials: 'same-origin'`; runbook curl examples updated. Tests cover
  missing/wrong header, cross-origin/cross-site rejection, bodyless
  rotate-token/PATCH/requeue, same-origin success, and gateway-header mode.
- **M3-SEC-04 chunked body cap:** pure ASGI `RequestBodyLimitMiddleware` buffers
  at most `MAX_REQUEST_BODY_BYTES` before replaying to the app, covering chunked
  requests without Content-Length as well as declared oversized bodies; tests
  assert 413 for chunked oversized and normal replay for small chunked.
- **M3-SEC-05 rate-limit ordering/enrollment:** device buckets are charged only
  after device-token verification (invalid tokens still recorded rejected as
  `unauthorized` but cannot drain a device bucket); enrollment has per-uid and
  global token buckets; bucket memory is bounded with O(1) eviction. Tests cover
  victim-bucket protection, enrollment drops, bounded buckets.
- **M3-SEC-06 operator audit:** authenticated/gateway actor is logged on
  `command_created`, `command_retry_created`, `device_disabled`/`device_enabled`,
  `device_token_rotated`, and `dlq_requeued`/`dlq_requeue_failed`; tests assert
  the actor for Basic auth and gateway header modes.
- **Robustness:** non-ASCII Basic credentials return 401 rather than raising;
  `sanitize_principal` shared in `app/identity.py`. HTTP Basic was later removed
  from the app per owner directive; CSRF/same-origin remains always active.
- **Runbook:** per-device MQTT enrollment/runtime credential provisioning,
  disable/rotation/decommission procedure documented for Gate P handoff.

Remaining production/infra items are unchanged (Gate P broker ACL/mTLS,
origin isolation M3-SEC-02, PostgreSQL TLS M3-SEC-07, deployed verification of
this hardening commit, QA/owner sign-off). Deploy requires Neeskens/Cruyff and
a fresh Jenkins build; local tests run on SQLite/in-memory.

## HTTP Basic removal and live verification (2026-12-18)

- Owner rejected the browser Basic login dialog; UI/UX directive bans HTTP
  Basic for device-manager, including opt-in. Basic auth code/settings
  (`API_AUTH_*`), `WWW-Authenticate` and the 401 login path were removed from
  the app; old Portainer Basic env is ignored. `/health` has no auth block.
- CSRF/same-origin protection remains always active on unsafe methods
  (`X-Device-Manager-CSRF: 1` + same-origin `Origin`/`Sec-Fetch-Site`).
- Tests: `test_console_and_api_have_no_basic_auth_challenge` verifies console/API
  paths return 200 without `WWW-Authenticate` and ignore stale/malformed
  Authorization headers; `test_production_single_user_console_has_no_login_prompt`
  verifies production startup; `test_csrf_protection_rejects_cross_site_and_missing_header`
  verifies 403 without Basic and 200 for same-origin writes. Full suite:
  **161 Python tests** at that commit, ruff clean; frontend 19 tests unchanged (later grid refinement: 22 frontend, 162 Python).
- **Live verification (2026-12-18, image `08963c8`):**
  - `HEAD https://magicbox.local/device-manager/` -> `HTTP/2 200`,
    `content-type: text/html; charset=utf-8`, Kong/uvicorn headers, CSP/nosniff/
    frame-deny present, **no `WWW-Authenticate` header**.
  - `GET /device-manager/api/v1/devices` -> `200 application/json` without
    credentials; stale `Authorization: Basic ...` header ignored -> `200`.
  - `/health` -> `200 {"status":"ok",...,"worker":{"alive":true,...}}` with no
    auth block.
  - CSRF live: `POST /api/v1/ops/dlq/requeue` without header ->
    `403 csrf_validation_failed`; with `X-Device-Manager-CSRF: 1` and
    `Origin: https://evil.example` -> `403 cross_origin_rejected`; with header
    and same-origin `Origin: https://magicbox.local` -> `200 {"requeued":0}`.
  - HTML response still `lang="it"`; no browser login dialog.

## Devices grid refinement (2026-12-18)

Owner feedback on the Devices grid screenshot: presentable table, usable column
sorting, standard refresh icon on "Aggiorna", and a modern paginator instead of
older-style edge buttons.

- Backend `GET /api/v1/devices` adds validated `sort` (`name`, `hardware`,
  `firmware_version`, `status`, `last_seen_at`) and `order` (`asc`, `desc`)
  query parameters, applied after filters before pagination; invalid values
  return `422 invalid_query`. Default order remains newest enrolled first for
  existing clients.
- Frontend Devices page:
  - sortable `<th>` headers with accessible button labels, `aria-sort` state
    and active sort chevrons; sorting resets to first page; date column starts
    descending, other columns ascending; UI defaults to `name` ascending.
  - table redesign: fixed column proportions, card radius/shadow, sticky header,
    centered cell alignment, UID chip, clearer firmware/descriptor hierarchy,
    status badge with dot, semantic `<time>` for last contact.
  - "Aggiorna" gets the standard refresh SVG icon (spins while refreshing,
    respects reduced motion).
  - paginator hidden for a single page; for multiple pages shows a compact
    footer with range summary and grouped numbered page buttons, chevron
    previous/next icon buttons, current page highlight and ellipsis for long
    ranges; touch targets 44 px.
- Tests: backend sorting/order/pagination/validation coverage
  (`test_device_sorting_and_validation`); frontend sorting/aria-sort, refresh
  icon/single-page paginator hidden, and numbered pagination/offset navigation.
  Suites: **162 Python tests**, **22 frontend tests / 6 files**, ruff/eslint
  clean, typecheck and builds (including `VITE_BASE_PATH`) green.
- **Live verification (2026-12-18, image `b02738e`):**
  - `GET /device-manager/api/v1/devices?sort=name&order=asc` -> 200 with
    `fake-deploy-001` then `fake-m2-rep-001` (tie-break by hardware UID);
    `order=desc` reverses the tie-break.
  - `GET ...?sort=last_seen_at&order=desc` -> 200 newest contact first
    (`fake-m2-rep-001` 16:49 before `fake-deploy-001` 16:20).
  - Invalid `sort=password` and `order=sideways` -> `422 invalid_query` RFC 7807.
  - Live console HTML references new bundle `index-C79h4G9z.js` /
    `index-y2iCfglh.css`; bundle contains sort labels, `refresh-icon`,
    `pagination-controls`, `sort-button`, `.devices-table` and `.uid-chip`.
  - With the current 2-device fleet the paginator is intentionally hidden (single
    page); multi-page numbered navigation is covered by frontend tests.

## Recent messages payload collapse (2026-12-18)

Owner feedback: the "Messaggi recenti" table showed every JSON payload in full,
creating very tall rows. Message payload/error cells now use a native
`<details>` disclosure (`MessageDetails`), collapsed by default with a compact
single-line summary (enrollment `uid · robotfile name`, heartbeat
`uptime · firmware`, generic key/value preview, or error text). Expanding shows
the formatted JSON in a labelled scrollable region capped at 280 px and the
error text when present. Tests in `DevicePage.test.tsx` cover closed default,
summary previews, expansion and error display. Frontend suite: **23 tests / 6
files**, lint/typecheck/build green; backend unchanged (162 Python tests).
Live deploy `0a9af26`: console 200; bundles `index-CxrzY3yI.js` /
`index-DDxcXA_-.css` contain the message details component and styles; live
message API returns payloads that render collapsed by default.

## Command confirmation simplification and RobotFile panel (2026-12-18)

Owner feedback: confirmation showed "con parametri {}" for commands with no
parameters, and a RobotFile view/download point was missing on the device page.

- Confirmation now always reads `Confermi l'invio del comando <name>?`; actual
  parameters appear in a separate `Parametri: ...` line only when present, never
  `{}`. Command detail hides an empty parameters block; descriptor command list
  drops the "senza parametri" suffix.
- Device detail includes a visible **RobotFile** panel with download link to the
  existing `.../descriptors/{descriptor_id}/robotfile` attachment endpoint and a
  lazy-loaded collapsed viewer (loading/error/retry states, focusable scroll
  region, YAML source shown verbatim).
- **RobotFile format is YAML only (owner correction):** downloads always
  `application/yaml; charset=utf-8` with filename
  `<name>-v<version>.robot.yaml`, `nosniff`, `no-store`. Parsed payload objects
  are serialized to YAML for `raw_yaml`; JSON text RobotFiles are rejected;
  legacy JSON stored rows are normalized to YAML on download; fake-device
  enroll/re-register send YAML source text.
- Backend tests verify YAML download headers/content, legacy JSON normalization,
  mapping-to-YAML storage, JSON text rejection, YAML fake-device payloads, and
  token absence/404s.
- Frontend tests (27 / 6 files): no-params confirmation and non-empty parameter
  line, RobotFile panel lazy fetch/download/region with verbatim YAML, empty
  params omitted on CommandPage. Python: **167 tests** green;
  ruff/eslint/typecheck/build green.
- Live verification of corrective deploy `4a282e1`: console 200; bundle
  `index-BsAzq6pj.js` has the RobotFile panel/confirmation and no JSON helper
  (`.robot.json` absent). Existing descriptor with legacy JSON storage downloads
  as `200 application/yaml; charset=utf-8` with
  `Content-Disposition: attachment; filename="greenhouse-thermostat-v1.robot.yaml"`,
  `nosniff`, `no-store`; 945-byte YAML body starts `channels:`, parses with the
  strict YAML parser and matches the active descriptor canonical hash.

## Hardware/firmware catalog and compatibility (2026-12-18)

Owner request: hardware table (`code`, `description`, `active`) and firmware
table (`hardware_id`, `version`, `description`, `active`), rejection of
RobotFiles with unknown/inactive hardware or firmware without inserting the
device, global compatibility recomputation on active toggles, and read-only
compatibility.

- Migration `0004_hardware_firmware` creates `hardware`, `firmware` and
  `devices.compatibility_disabled`; RobotFile parser accepts catalog-style
  hardware codes such as `ESP32_2018`.
- Enrollment/re-registration reject unknown, mismatched or inactive
  hardware/firmware with `invalid_robotfile` (path `hardware` or
  `firmware_version`) and create/update no device/descriptor.
- API startup and catalog create/update run `reconcile_device_compatibility`:
  incompatible devices become disabled; auto-disabled devices return active when compatible
  again (waiting for fresh contact); manually disabled devices stay disabled.
  Device responses expose read-only `compatible`; catalog/device writes reject
  a `compatible` field; console displays only read-only compatibility and
  editable `Attivo` toggle. `GET /api/v1/devices?compatible=false` filters.
- Console routes `/hardware` and `/firmware` with catalog tables/forms/toggles;
  Devices page compatibility filter/label; Device detail read-only compatibility
  and blocked enable when incompatible.
- Tests: `tests/test_catalog.py`, migration/descriptor updates, four frontend
  test files (`HardwarePage`, `FirmwarePage`, compatibility filter/detail).
  Suites: **175 Python**, **32 frontend / 8 files**; ruff/eslint/typecheck/build
  green.
- Live verification (deployed `e218d88` + `d52b4d0` + `5eabf85`): console 200;
  bundle `index-D3ZaAIcR.js` / `index-CUtRAIAK.css` contains both catalog pages,
  compatibility filter/label and read-only notices; catalog GETs return empty
  lists ready for owner loading; startup reconciliation disabled both existing
  incompatible live devices (`compatible=false`, `status=disabled`), with
  `devices?compatible=false` total 2 and `?compatible=true` total 0; invalid
  hardware 422 `invalid_code`, missing firmware PATCH 404 `firmware_not_found`,
  no-CSRF POST 403; no live test rows inserted.

## Catalog fixtures and responsive side menu (2026-12-18)

- Migration `0005_catalog_fixtures` seeds deterministic official starter rows:
  `ESP8266` (ESP8266EX, 2014) with Arduino Core `2.3.0` (2016-06-23) and
  `3.1.2` (2023-03-20); `RPI_PICO` (Raspberry Pi Pico, 2021) with Pico SDK
  `1.0.0` (2021-01-20) and `2.3.1` (2026-09-04). Official source URLs are
  recorded in `.docs/analysis/hardware-firmware-catalog.md` and the migration
  docstring; `ESP8286` was treated as the real ESP8266 part.
- `tests/test_migrations.py` verifies the seeded rows, active status, release
  dates and RobotFile compatibility for all four firmware versions.
- Console navigation is now a responsive left sidebar: grouped links
  (Operatività/Dispositivi, Catalogo/Hardware e Firmware), sidebar brand and
  health badge on desktop; sticky top bar with hamburger trigger, off-canvas
  drawer, backdrop and Escape/route/link close below 900px. `App.test.tsx`
  covers the sidebar landmark, grouped links, active state and drawer
  accessibility. Frontend suite **32 tests / 8 files**.
- Suites: **175 Python**, **32 frontend / 8 files**; ruff/eslint/typecheck/build
  green.
- Live verification (build #40 SUCCESS, deployed `f43ee43`, bundle
  `index-DfQn0wuY.js` / `index-U45dhOFG.css`): console `200`; hardware returns
  2 seeded rows (`ESP8266`, `RPI_PICO`) and firmware 4 (`2.3.0`, `3.1.2`,
  `1.0.0`, `2.3.1`) with active status/descriptions/dates; filters
  `?hardware=ESP8266` and `?hardware=RPI_PICO` return 200 total 0; legacy
  `esp32` live devices remain disabled/incompatible; bundle contains sidebar
  labels/aria and CSS contains 252px sticky sidebar plus `@media
  (width<=900px)` off-canvas drawer rules; `/health` ok. Neeskens fixed the
  pre-existing M3 dashboard soak test in `f43ee43` (175 tests green).

## Newer Espressif fixture added (2026-12-18)

- Follow-up to owner request for a newer version than `ESP8266EX (2014)`:
  ESP8266EX is still Espressif's current ESP8266 part with no newer published
  silicon revision; its newer firmware (`2.3.0`/`3.1.2`) is already present.
- Migration `0006_newer_espressif_fixture` adds hardware `ESP32_C3`
  (Espressif ESP32-C3 RISC-V Wi-Fi 4 + Bluetooth 5 (LE) SoC) with active
  ESP-IDF `5.5.1` (2025-09-01) and `6.1.1` (2026-11-16) firmware rows,
  deterministic IDs, official source URLs in migration docstring/docs.
- `tests/test_migrations.py` updated to assert 3 hardware rows / 6 firmware
  rows, active state, release dates and RobotFile compatibility for both new
  versions. Suites unchanged: **175 Python**, **32 frontend / 8 files**;
  ruff/eslint/typecheck/build green.
- Live verification (`dcf8886`, bundle `index-Df4-lMrR.js`): `/api/v1/hardware`
  returns 3 active rows (`ESP32_C3`, `ESP8266`, `RPI_PICO`), `/api/v1/firmware`
  returns 6 active rows including `ESP32_C3` `5.5.1` and `6.1.1` with dates;
  `?hardware=ESP32_C3` returns 200 total 0; console 200 and `/health` ok.

## Firmware numbering starts at 1.0.0 (2026-12-18)

- Owner directive: firmware versions must not start at upstream numbers like
  `2.3`; the catalog must start at `1.0.0`.
- Migration `0007_firmware_versions_1_0_0` renumbers the six seeded firmware
  rows in place (deterministic IDs, same hardware/active state, release dates
  preserved in descriptions) so `ESP8266`, `RPI_PICO` and `ESP32_C3` each have
  active firmware `1.0.0` and `1.1.0`.
- Upstream provenance retained in migration docstring/docs: Arduino Core
  2.3.0 (2016-06-23) -> 1.0.0, 3.1.2 (2023-03-20) -> 1.1.0; Pico SDK 1.0.0
  (2021-01-20) -> 1.0.0, 2.3.1 (2026-09-04) -> 1.1.0; ESP-IDF v5.5.1
  (2025-09-01) -> 1.0.0, v6.1.1 (2026-11-16) -> 1.1.0.
- `tests/test_migrations.py` asserts every hardware has exactly
  `["1.0.0", "1.1.0"]`, active state, source dates and RobotFile compatibility
  for all six versions. Suites unchanged: **175 Python**, **32 frontend / 8
  files**; ruff/eslint/typecheck/build green.
- Live verification (deploy `93e362a`): `/api/v1/hardware` returns 3 active
  rows (`ESP8266`, `RPI_PICO`, `ESP32_C3`); `/api/v1/firmware` returns exactly
  6 active rows, `1.0.0` and `1.1.0` for each hardware, preserving release
  dates in descriptions (Arduino Core 2016-06-23/2023-03-20, Pico SDK
  2021-01-20/2026-09-04, ESP-IDF 2025-09-01/2026-11-16). Hardware filters
  `ESP8266`/`RPI_PICO`/`ESP32_C3` return `200`; console `200`; `/health` ok;
  no test devices created.

## Shared sortable table widget and block paginator (2026-12-18)

- Owner feedback: hardware and firmware tables must be identical to the devices
  table, use the same widget, be sortable on every column and have the block
  paginator.
- Added `frontend/src/components/DataTable.tsx` shared by `DevicesPage`,
  `HardwarePage` and `FirmwarePage`; moved `paginationSequence`/sort helpers to
  `frontend/src/lib/table.ts`. Hardware columns (Codice, Descrizione, Attivo)
  and Firmware columns (Hardware, Versione, Descrizione, Attivo) are all
  sortable locally; devices keep server-side sort/order. All three use the same
  `.devices-table` styling, accessible region/caption, 44px sortable headers
  with `aria-sort`, and the same always-visible block paginator (page size 10,
  numbered pages/ellipsis, disabled edge arrows, `Mostrando x–y di z`).
- Frontend tests updated/added: devices single-page paginator now visible;
  hardware and firmware sorting/pagination tests cover every column, `aria-sort`,
  page 2 blocks and reset to page 1 on sort. Frontend suite **34 tests in 8
  files**; lint/typecheck/build green; Python unchanged (**175** tests).
- Live verification (`7b7507b`, bundle `index-Bn3GotJP.js` /
  `index-Dkzg_7iB.css`): console `200`; JS contains
  `Paginazione dispositivi`/`hardware`/`firmware` and renders shared
  `Ordina per <colonna>` headers; CSS has `.devices-table`/`.pagination` and
  no fixed `nth-child` widths; live APIs return 3 hardware / 6 firmware rows;
  `/health` ok.

## Catalog form alignment and active toggle switch (2026-12-18)

- Owner feedback: Nuovo firmware field alignment awkward and the native Attivo
  checkbox ugly.
- Replaced `.filters-grid` in Hardware/Firmware creation forms with dedicated
  aligned `.catalog-form-grid-firmware` / `.catalog-form-grid-hardware` grids
  (`align-items: end`, column proportions, 2-column wrap at 820px and
  1-column at 560px); controls fill their fields and share 44px height.
- Added `frontend/src/components/ToggleSwitch.tsx`: accessible
  `role="switch"` inside a 44px bordered control matching inputs, with green
  track, moving thumb and `Attivo`/`Disattivato` text; field label `Stato`;
  same switch used by Hardware and Firmware forms.
- Added form tests for both pages: aligned grid class, switch role/name,
  visible state text, posting `active: false`, reset to `Attivo` after create.
  Frontend suite **36 tests in 8 files**; Python unchanged (**175** tests);
  lint/typecheck/build green.
- Live verification (`909bdf2`, bundle `index-B1F7CKGV.js` /
  `index-z3aeRmeF.css`): console `200`; JS contains switch/form-grid classes;
  CSS contains aligned grid proportions, switch styles and `width<=820px` /
  `width<=560px` breakpoints; live APIs 3 hardware / 6 firmware; `/health` ok.

## Hardware and firmware catalog filters (2026-12-18)

- Owner feedback: Hardware and Firmware views had no filters.
- Added `.filters` panels matching Devices on both catalog pages:
  - Hardware: Stato (`Tutti`/`Attivo`/`Disattivato`) and Cerca (code or
    description).
  - Firmware: Stato, Hardware select (loaded catalog rows by id, labelled by
    code) and Cerca (hardware code, version or description).
- Toolbar live count (`N hardware/firmware` or `X di N ... · filtri attivi`),
  `Azzera filtri` in toolbar and filtered empty state (`Nessun hardware
  trovato` / `Nessun firmware trovato`); filters reset to page 1 and feed the
  shared sorting/block paginator; filtering is client-side over the loaded
  list so no API change was required.
- Added `HardwarePage filters` and `FirmwarePage filters` tests covering
  search, status, hardware select, counts, empty state and reset. Frontend
  suite **38 tests in 8 files**; Python unchanged (**175** tests);
  lint/typecheck/build green.
- Live verification (`0649c3f`, bundle `index-kDi8e2-C.js` /
  `index-z3aeRmeF.css`): console `200`; JS contains both filter forms, search
  placeholders, filtered empty states and `Azzera filtri`; live APIs 3
  hardware / 6 firmware; `/health` ok.

## Celery ingest worker, gateway and Beat (2026-12-18)

- Owner asked for Celery-based incoming device-message handling with a
  dedicated Portainer service. Added `celery==5.7.0` and the app-side Celery
  runtime:
  - `app/celery_app.py`: AMQPS broker from `QUEUE_*` with CA/hostname
    verification, JSON-only serializer, durable direct queue/exchange
    `dm.celery`, publisher confirms, `task_acks_late`,
    `task_reject_on_worker_lost`, no result backend, prefetch 1, remote control
    off, worker concurrency 1 (rate-limit semantics), Beat schedule for
    heartbeat (5 s), offline sweep (10 s), command timeout (5 s), rollups
    (300 s), fleet sample (60 s), retention (3600 s).
  - `app/tasks.py`: Celery ingest/command tasks wrapping existing `IngestWorker`
    and `CommandDispatcher`; process runtime cached per child, reset/validated
    on worker init, closed on shutdown, process-unique MQTT client id; transient
    ingest failures map to existing RabbitMQ retry queues (TTL back to
    `dm.ingest`), permanent failures to raw `dm.ingest.dlq`, bounded command
    retries preserved; periodic task wrappers for all maintenance jobs.
  - `app/ingest_gateway.py`: stateless relay consuming raw `dm.ingest` and
    `dm.commands`, forwarding JSON Celery tasks to `dm.celery`, ack only after
    confirmed publish, nack/requeue + backoff on failure.
  - Legacy `python -m app.worker` kept for fallback/harness only; do not run
    alongside the Celery gateway.
- Tests: new `tests/test_celery.py` (11 tests) covering broker URL/TLS/local
  and missing-credential/TLS fail-closed, config/queue/beat schedule, gateway
  forward/ack/nack and reconnect loop, ingest enrollment/permanent errors,
  retry headers/DLQ mapping, command wrapper/retry mapping, eager task
  entrypoint, periodic wrappers and unique MQTT client id. Full suites:
  **209 Python tests**, **46 frontend tests / 8 files**; ruff clean.
- Portainer/ACL activation (`worker`, `beat`, `gateway` services, `dm.celery`
  queue permission) belongs to Neeskens/Cruyff; `deploy/stack.yml` was not
  edited by Rep. Deployment/live verification recorded after infra activation.

## App-wide functional review and corrections (2026-12-18)

Owner reported an incompatible device still exposing an unlocked `Invia comando`
form (screenshot with native checkbox and enabled `Prepara comando`) and asked
for a full application review of every feature and correction of all such
defects. Findings fixed:

1. **Command controls gated by device availability** (`DevicePage`,
   `CommandPage`, `lib/deviceCommands.ts`): command selector/form is no longer
   rendered when the device is incompatible, disabled, offline, has no active
   descriptor or the descriptor declares no commands. Each state shows a
   specific Italian reason; the page banner is not duplicated for incompatible
   devices; the history shortcut `Vai a Invia comando` only appears when
   enabled. `CommandPage` fetches device state and hides `Invia nuovo comando`,
   `Riprova comando` and the retry confirmation when the device is unavailable,
   closing the confirmation if the poll detects unavailability. Status-change
   confirmation closes on status/compatibility changes and cannot confirm an
   enable of an incompatible device after a poll.
2. **Boolean command parameters use the shared styled `ToggleSwitch`**
   (`CommandForm`, `ToggleSwitch`): no visible native checkbox remains; the
   switch renders `Sì`/`No`, keeps `role="switch"`, `aria-required`,
   `aria-invalid` and `aria-describedby`; form uses `noValidate` so custom
   Italian validation is always shown; editing clears the field error and
   server errors close the confirmation panel; fallback error copy is Italian.
3. **Device hardware filter** (`DevicesPage`, `app/api/devices.py`): removed
   hardcoded legacy `esp32`/`rpi_pico` option seeding that returned 422; options
   load from the hardware catalog and merge observed device hardware codes;
   backend accepts a catalog code or an observed device hardware code, so
   legacy incompatible devices remain filterable while unknown codes still 422.
4. **Catalog pages error states** (`HardwarePage`, `FirmwarePage`): initial load
   failure shows only the error with retry instead of also rendering the
   misleading `Nessun hardware`/`Nessun firmware` empty state.
5. **Catalog mutability integrity** (`app/api/schemas.py`,
   `app/catalog/service.py`, `app/api/catalog.py`): hardware `code` and firmware
   `version` are immutable after creation (PATCH with those fields returns 422
   `invalid_request`); only `description`/`active` can be patched via API and
   the console exposes only the `Attivo` switch. Firmware lists now use natural
   version ordering (`1.2.0` before `1.10.0`) instead of lexical SQL order.
6. **Command guard ordering and dispatch** (`app/commands/service.py`,
   `app/commands/dispatcher.py`): create_command reports `device_incompatible`
   before `device_disabled` for incompatible auto-disabled devices (compatible
   manually disabled devices still return `device_disabled`); dispatcher fails
   pending commands with `Device incompatible before dispatch` if the catalog
   changed after queueing instead of publishing downlink.
7. **Localized API errors** (`frontend/src/api.ts` `apiErrorMessage`): known
   problem codes are mapped to Italian operator messages (offline/disabled/
   incompatible/catalog/CSRF/queue etc.) instead of showing raw English
   Problem Details; unknown codes keep their detail with the page fallback.
   Descriptor field types in the console are localized (`Stringa`, `Intero`,
   `Numero`, `Booleano`, `Elenco`).

Verification: **209 Python tests** (3 new: immutable catalog PATCH, natural
firmware order, observed legacy hardware filter, dispatcher incompatibility and
incompatible command reason checks included in updated catalog/command tests;
`test_catalog.py` existing assertions extended) and **46 frontend tests in 8
files** (new gating/error/switch tests across DevicePage, CommandPage,
CommandForm, DevicesPage, HardwarePage); ruff check/format clean; ESLint,
TypeScript, production build including `VITE_BASE_PATH=/device-manager/` green.
Live verification (commit `386a16b`, bundle `index-5q_UK18D.js` /
`index-BH6w5gxL.css`, `/health` ok): bundle contains `Invio non disponibile`,
`command-blocked`, the gate messages and `switch-control`; command POST on the
legacy incompatible device returns 409 `device_incompatible`; hardware filter
`?hardware=esp32` returns 200 total 2 and unknown code 422 `invalid_query`;
hardware code / firmware version PATCH return 422 `invalid_request`; live
catalog remains 3 hardware / 6 firmware with natural `1.0.0`/`1.1.0` order.

## Circuit Playbook: dynamic kit, LEGO steps, HTML/PDF and storage (2026-12-18)

- Simulator top bar **Playbook** opens a dialog that validates the current
  project through the shared compatibility rules, generates and stores a
  deterministic Playbook snapshot, shows the grouped dynamic kit and warnings
  for unconnected widgets, and offers **Apri in nuova scheda** (`target=_blank`,
  `rel=noopener noreferrer`) and **Scarica PDF** download links.
- Kit aggregation: board/breadboard (10×30 default → 400 points), LEDs by
  colour, resistors by value, pushbuttons by NA/NC, power by voltage, wires
  grouped with colour breakdown/length range; unconnected widgets remain
  visible under `Pezzi extra nel banco` without steps; total pieces includes
  wires; "Serve anche a casa" lists USB/PC uncounted.
- LEGO-style steps: preparation, component placement (polarity/resistor/button
  tips, exact wire coordinates), one step per coloured wire, final checklist
  derived from the circuit; child-friendly Italian, safety rules, honest
  virtual-bench wording.
- Standalone self-contained HTML (inline CSS/SVG, no scripts/external URLs,
  A4 print CSS, mobile layout, checkboxes, breadboard guide, cover, final
  "Accendi e gioca" with troubleshooting) rendered from the same manifest as
  the dependency-free A4 PDF generator (pypdf parses pages and Italian text).
- Storage: MagicBox RustFS S3-compatible backend (`PLAYBOOK_STORAGE_BACKEND=s3`,
  `https://magicbox.local:9100`, path-style, `us-east-1`, MagicBox CA, bucket
  `device-manager-playbooks`, prefix `device-manager/playbooks`) uploading
  `manifest.json`, `kit.json`, `playbook.html`, `playbook.pdf` per snapshot,
  plus local filesystem fallback (`PLAYBOOK_STORAGE_DIR`) for dev/tests; DB
  migration `0009_simulator_playbooks` mirrors snapshot blobs/metadata with
  idempotent reuse by content hash and retention (latest 5 revisions).
- API: `POST /api/v1/simulator/playbook` (201 new / 200 reuse, 422 invalid
  project with Italian errors, 503 storage unavailable), `GET .../{id}`,
  `GET .../{id}/view` (HTML + strict CSP inline style only), `GET .../{id}/pdf`
  (attachment PDF).
- Tests: **209 Python tests**, **74 frontend tests in 10 files**; ruff,
  ESLint, typecheck, build/base-path build green.
- Live verification (commit `edc349f`, bundle `index-Cj8LIDWo.js` /
  `index-BN7aoizh.css`): generated stored Playbook revision 1 (ESP8266 1.0.0,
  kit 11 pieces, 11 steps), idempotent reuse `200 created:false` same id;
  HTML view stored/content/CSP inline-style+nonsniff, no scripts/external URLs;
  PDF 83 KB valid 15 pages parsed by pypdf with kit/steps/final text; panel
  strings live; sim devices 0; `/health` ok. Snapshots stored under
  `PLAYBOOK_STORAGE_DIR=/app/storage/playbooks` + PostgreSQL mirror; infra can
  mount MagicBox storage at that setting.

### Playbook S3 (MagicBox RustFS) backend verification

- Added `app/simulator/playbook_store.py`: `S3PlaybookStore` (boto3 SigV4,
  path-style, HTTPS with `/run/magicbox-ca.crt`, lazy client, auto-create
  bucket when missing, upload manifest last, best-effort cleanup of partial
  uploads and deleted revisions) and `LocalPlaybookStore` fallback.
- Config/env: `PLAYBOOK_STORAGE_BACKEND` (`s3`/`local`), `PLAYBOOK_S3_ENDPOINT`,
  `PLAYBOOK_S3_REGION`, `PLAYBOOK_S3_BUCKET`, `PLAYBOOK_S3_PREFIX`,
  `PLAYBOOK_S3_ACCESS_KEY`, `PLAYBOOK_S3_SECRET_KEY`, `PLAYBOOK_S3_CA_PATH`,
  `PLAYBOOK_S3_PATH_STYLE`, `PLAYBOOK_S3_AUTO_CREATE_BUCKET`; secret never
  included in manifest/logs (SecretStr).
- Tests `tests/test_playbook.py` (7 tests total): fake S3 client verifies four
  objects under `s3://device-manager-playbooks/device-manager/playbooks/
  project-serra-intelligente/0001-<hash>/`, PDF/HTML bytes and content types,
  manifest storage metadata, DB `storage_path`, API view/PDF still served,
  idempotent reuse without extra writes; missing bucket triggers `CreateBucket`
  and succeeds; partial/upload failure cleanup returns 503 and leaves one
  prior row; missing credentials and non-HTTPS non-local endpoint return 503.
  Existing local backend, retention, validation tests remain green.
- Full checks: **209 Python tests**, **74 frontend tests**; ruff/ESLint/
  typecheck/build green.
- Infra completed by Neeskens: dedicated RustFS bucket
  `device-manager-playbooks` created (empty), scoped app user restricted to
  `arn:aws:s3:::device-manager-playbooks/device-manager/playbooks/*` with
  Get/Put/Delete (AccessDenied outside prefix and on ListBuckets; no root
  credentials); Portainer stack env `PLAYBOOK_STORAGE_BACKEND=s3`,
  `PLAYBOOK_S3_ACCESS_KEY`, `PLAYBOOK_S3_SECRET_KEY`, compose mapping
  (`deploy/stack.yml`, commit `a223ffa`), stack healthy on new image.
- **Live S3 verification (2026-12-18)**: after Neeskens' DB reset (0 devices,
  0 Playbooks, 3 hardware/6 firmware), live `POST
  /api/v1/simulator/playbook` with ESP8266 1.0.0 Python project "Serra
  intelligente S3" returned **201 revision 1** with
  `storage: {backend: "s3", path: "s3://device-manager-playbooks/device-manager/playbooks/project-serra-intelligente-s3/0001-b9aba75e9913"}`
  and `files: {manifest: manifest.json, html: playbook.html, pdf: playbook.pdf,
  kit: kit.json}`; identical repeat POST returned **200 created:false** same
  `playbook_id`/revision 1; GET by id returned same s3 storage path; stored
  HTML view 200 (50,377 bytes, kit/step/final checks, no script/http URLs,
  inline-style-only CSP + nosniff); stored PDF 200 (56,571 bytes `%PDF-`,
  11 pages parsed with pypdf, attachment filename
  `playbook-serra-intelligente-s3-r1.pdf`); LED colour change produced **201
  revision 2** new id with
  `s3://device-manager-playbooks/device-manager/playbooks/project-serra-intelligente-s3/0002-7aaadcea029c`;
  both revisions view/pdf 200 (rev2 view 50,377 bytes, PDF 56,585 bytes);
  `/health` ok, 0 simulator virtual devices. Credentials never appear in
  responses/manifests/logs; with pre-created scoped bucket the app used normal
  PutObject (no CreateBucket/root needed).

## Simulator MicroPython + static RobotFile compatibility (2026-12-18)

Owner requirement: circuit compatible with hardware/firmware and RobotFile
defined statically inside the MicroPython project. Binding spec applied across
templates, compile, promotion, Flash and AI assistant.

- All templates are MicroPython projects with one top-level static
  `ROBOTFILE_YAML` YAML v1 literal; C++ template/compiler branch removed;
  `cpp` requests blocked with clear Italian diagnostic.
- Static RobotFile extracted via AST (`app/simulator/robotfile.py`), validated
  with the existing YAML v1 parser; missing/dynamic/nested/duplicate/JSON/
  invalid/hardware-firmware-mismatched descriptors blocked.
- Circuit validated against selected active catalog hardware/firmware: exactly
  one board matching hardware; wire ports and firmware `Pin(...)` constants
  must exist in the board pinout; descriptor channels and commands must be
  referenced by firmware.
- Promotion enrolls the extracted static YAML (no backend-built descriptor);
  Flash re-extracts and rejects descriptor changes with `robotfile_mismatch`.
- Assistant prompt/schema/validation/output validator are MicroPython-only and
  enforce the same rules; real local DeepSeek call returned valid MicroPython
  static-RobotFile proposal (1559 bytes compiled).
- UI: MicroPython labels, static RobotFile note in editor and Flash wizard,
  compile sends circuit; legacy C++ stored projects/devices blocked with
  Italian banner and **Rigenera dal template MicroPython** button.
- Tests: **209 Python tests**, **74 frontend tests in 10 files**; ruff,
  ESLint, typecheck, build and base-path build green.
- Live verification (commit `dd833d0`, bundle `index-BGWBq2PK.js` /
  `index-CNd7xoWc.css`): 6/6 live templates MicroPython with static
  `ROBOTFILE_YAML`; compile ESP8266 1.0.0 valid circuit success 1463 bytes;
  missing RobotFile / `cpp` / bad pin `D99` / missing circuit blocked; wrong
  board promotion 422 `compile_failed` with 0 simulator devices before/after;
  bundle/CSS contain MicroPython/static RobotFile/legacy regenerate strings and
  no `C++ / Arduino` / `void setup()`; `/health` ok.

## Circuit simulator RAD/IDE (2026-12-18)

New menu entry **Simulatore** (`/simulator`) delivers a test-lab circuit
simulator and firmware RAD/IDE:

- **Circuit workspace** (`frontend/src/simulator/CircuitCanvas.tsx`,
  `circuit.ts`): palette with Breadboard, catalog hardware boards (ESP8266,
  RPI_PICO, ESP32_C3 loaded from active templates), LED, Resistenza, Pulsante
  and Alimentazione; HTML drag & drop from palette (plus click-to-add for
  accessibility/touch); select/drag components; rotate 90° (button or R);
  delete component/wire (button, Delete/Backspace); zoom controls + mouse
  wheel + pan; breadboard with two internally connected strips; port-based
  wiring with orthogonal curve wires; solver computes power/ground continuity,
  LED lit state, pushbutton behavior, short-circuit and LED-without-resistor
  warnings; starter example circuit lights an LED through a resistor.
- **Embedded AI circuit assistant**: PydanticAI Agent + DeepSeek provider
  configured in `config/assistant.yaml` (model settable by owner, no secrets);
  `DEEPSEEK_API_KEY` from `.env`; prompt + current project + optional file
  upload; typed structured proposal validated server-side (active catalog,
  board match, ports, widget properties, virtual compiler) with PydanticAI
  `ModelRetry`; proposal-only with explicit `Applica proposta`; Italian error
  mapping; up to 3 bounded in-memory attachments (txt/md/PDF extraction,
  photos PNG/JPG/WebP sent directly to vision-capable `deepseek-flash` as
  image parts; no server tesseract).
- **Widget palette with properties**: every palette item is a widget with a
  persisted `properties` object and a dedicated **Proprietà widget** inspector
  (LED colour with live rendered state/glow, resistor value with presets and
  validation, pushbutton cap colour + NA/NC contact solver and badge, power
  3.3/5 V, breadboard white/black/blue body, board blue/green/black theme,
  custom name, reset/rotate/delete); legacy stored circuits normalize defaults;
  properties survive promotion/Flash circuit JSON.
- **Elastic wires**: stretch a wire by dragging its body to create a bend
  (5 px snap, smooth curve through waypoints), drag bend handles with pointer,
  move with arrow keys (±10 px, Shift ±2 px), remove bend with Delete or
  double-click, central `+` handle to add a bend, **Proprietà filo** inspector
  with wire colour (Blu/Rosso/Verde/Giallo/Viola/Azzurro), Aggiungi piega,
  Rimuovi piega, Raddrizza filo, Elimina filo; wires/colours/bends persist in
  project, promotion, Flash and backend circuit JSON; wiring mode returns to
  select with the new wire selected.
- **Firmware templates and editor** (`SimulatorCodeEditor.tsx`,
  `app/simulator/templates.py`, `app/simulator/compiler.py`): templates
  generated per active catalog hardware/firmware (C++/Arduino for ESP boards,
  MicroPython for RPI_PICO), auto-preloaded when selecting a template; line
  numbered editor (Tab insert, Ctrl+Enter compile); deterministic virtual
  compiler with diagnostics line/column (balanced delimiters + setup/loop for
  C++, AST parse for Python), artifact id, size and SHA-256 checksum. Clearly
  labelled virtual compiler (no cross-toolchain installed).
- **Virtual device promotion and interaction** (`app/simulator/service.py`,
  `app/api/simulator.py`, migration `0008_simulator_devices`,
  `SimulatorPage.tsx`): promote creates a real registry device with generated
  RobotFile descriptor (telemetry channel + set_relay/read_sensor commands),
  credential hash and online heartbeat; simulator panel polls device state,
  sends heartbeat/telemetry, lists incoming commands and sends command_ack /
  command_result through trusted simulator ingress paths that reuse the normal
  domain services; device appears in Dispositivi and device-detail pages.
- **Flash wizard** (`FlashWizard.tsx`): 4 guided steps Verifica → Compila →
  Destinazione (existing compatible virtual device or create new) → Flash;
  validates template, requires successful compile, recompiles on flash, stores
  artifact checksum/size/flashed_at, refreshes heartbeat and shows exact
  success/error diagnostics. Explicitly virtual Flash (test-lab): no physical
  hardware is programmed.
- **Tests**: `tests/test_simulator.py` (3 tests covering templates, compiler
  valid/error cases, promote/ingest/commands/flash, active catalog
  requirement); migration table assertion; frontend
  `src/simulator/circuit.test.ts` (7 solver/geometry tests) and
  `src/pages/SimulatorPage.test.tsx` (4 workspace/virtual/Flash tests) plus
  App route/menu test; widget inspector editing and persisted properties across
  all palette widgets; elastic wire paths/bends/UI and persistence; total
  **211 Python tests** and **75 frontend tests in 10 files**; ruff/ESLint/typecheck/build green.
- Embedded assistant live evidence (commit `f4369ae`, bundle
  `index-CpLoxQdQ.js` / `index-CNd7xoWc.css`): assistant panel/upload/apply/
  error strings live; status endpoint returns deepseek/deepseek-chat with
  `ready:false` and Italian key-missing message; propose returns 503
  `assistant_api_key_missing`; `/health` ok. Real DeepSeek call verified
  locally with the owner-provided key (saved in local `.env.app.local`, mode
  600): valid ESP8266 proposal with board/resistor 220 Ω/red LED, D1→resistor→
  LED→GND wires, firmware compiles (83 bytes); deployed Portainer env still
  needs `DEEPSEEK_API_KEY` added by Neeskens/Cruyff.
- Assistant vision/photos/multiple upload update: `config/assistant.yaml`
  switched to `deepseek-flash` (DeepSeek-V4.1-Flash, text+image modalities),
  timeout 120 s, max output 32768 (reasoning tokens included); attachments
  model accepts up to 3 files (txt/md/pdf + png/jpg/jpeg/webp photos) within
  5 MB total; photos validated by PNG/JPEG/WebP signature/MIME and sent as
  PydanticAI `BinaryContent` image parts to the vision model; PDFs still use
  pypdf extraction; no tesseract/OCR dependency. Backend 8 tests in
  `test_assistant.py` (real/mock image part captured, multi-file, count limit,
  signature validation, status model deepseek-flash), 211 Python tests total,
  75 frontend tests; local real DeepSeek vision call with a generated red
  square returned `Rosso` and a valid proposal (board + LED rosso + 220 Ω,
  static ROBOTFILE_YAML), validation `valid`. Live deploy (commit `86c4e82`,
  bundle `index-DXukTxFO.js` / `index-BG1RuItq.css`): status returns
  `deepseek-flash`; bundle has multi-file/photo upload UI (`Allega file o
  foto`, `Fino a 3 file`, `foto PNG/JPG/WebP`, `Allegati selezionati`, no OCR
  string); live valid PNG passes upload validation then returns 503
  `assistant_api_key_missing` (Portainer env still lacks key); fake PNG returns
  422 `attachment_invalid`; `/health` ok.
- Elastic wires live evidence (commit `3d85fd7`, bundle `index-BVJh8NKp.js` /
  `index-CGavskRm.css`): wire inspector/bend/handle/straighten strings and
  classes present; `/health` ok; 6 templates, 0 simulator devices, 2 devices
  unchanged.
- Widget properties live evidence (commit `559adb6`, bundle
  `index-GPf4GoEl.js` / `index-DCDnmEsU.css`): inspector/property strings and
  classes present; `/health` ok; 6 templates, 0 simulator devices, 2 devices,
  3 hardware, 6 firmware unchanged.
- Initial simulator live evidence (commit `5b1aef7`, bundle `index-UkT00eb5.js` /
  `index-D-h2EwBx.css`): simulator menu/workspace/Flash strings live; 6 active
  templates (ESP32_C3/ESP8266 C++, RPI_PICO MicroPython); live compile ESP8266
  1.0.0 success 501 bytes `simulated: true`, broken C++ returns diagnostic line
  1 col 14; simulator devices total 0; 2 devices, 3 hardware, 6 firmware and
  `/health` unchanged ok.


## C11 bare-metal firmware migration (2026-12-18)

Owner direction: **all simulator firmware must be written in C** (no Arduino,
no C++, no MicroPython), with Krol's binding bare-metal C specification
(seq3553/seq3566). This supersedes the earlier MicroPython-only templates and
validation.

- `app/simulator/templates.py`: every active catalog hardware/firmware template
  (ESP8266, RPI_PICO, ESP32_C3 plus dynamically created boards) is now C11
  bare-metal: `#include <stdint.h>`, `<stdbool.h>`, `<string.h>`, `"bsp.h"`,
  static `static const char ROBOTFILE_YAML[] = "...";` module-level literal,
  channel/command string constants, `#define` pin macros, `int main(void)`
  with BSP init, `for (;;)` superloop, timer telemetry send, command polling/
  ack/result, watchdog kick, static allocation and `volatile` relay state.
  Template language is `"c"`, description says **Template C bare-metal**.
- `app/simulator/c_source.py`: deterministic C11 lexer/subset validator with
  Italian line/column diagnostics: rejects MicroPython (`def`, `import`,
  `from ... import`, `Pin(...)`, `print(...)`, triple quotes), Arduino
  (`Arduino.h`, `setup/loop`, `pinMode`, `digitalWrite/Read`, `analog*`,
  `delay/millis`, `Serial`, `String`), C++ (`class`, `namespace`, `template`,
  `new/delete`, `try/catch/throw`, `using`, `::`, `std::`, etc.), non-allowed
  headers, unbalanced delimiters, missing `int main(void)` or superloop/ISR,
  unknown/invented calls outside the documented BSP/libc whitelist, unsafe
  printf/string functions and dynamic heap allocation; resolves `#define`
  numeric/string constants for pins and RobotFile coherence.
- `app/simulator/robotfile.py`: lexer-based extractor for exactly one
  top-level `static const char ROBOTFILE_YAML[] = "..."` C string literal
  (YAML v1; rejects missing, macro/variable/call, pointer, non-static/non-const,
  nested, duplicated, JSON and invalid descriptors).
- `app/simulator/compiler.py`: `LANGUAGES = {"c"}`; any other language fails
  with «Tutti i progetti devono essere C11 bare-metal (`c`)»; C subset
  diagnostics line/column; checksum/size/artifact id for virtual Flash.
- `app/simulator/compatibility.py`: language `"c"`, C static RobotFile
  coherence, C string references for channels/commands, pin validation through
  `bsp_gpio_init/write/read/toggle` numeric/string/`#define` constants against
  board pinout; shared by compile, Playbook, promotion, Flash and assistant.
- `app/simulator/service.py`: C language errors/messages; promotion enrolls
  extracted static YAML; Flash re-extracts and rejects changed descriptor
  (`robotfile_mismatch`). BSP boundary documented: minimal `bsp.h` for GPIO/
  timer/UART/watchdog/transport; ESP Wi-Fi/TLS vendor/ROM and Pico W CYW43
  driver remain outside own bare-metal application; virtual Flash only until
  Gate P/pinned toolchain.
- `app/assistant/{schemas,validation,service}.py`: `language: Literal["c"]`;
  system prompt rewritten as electronics/IoT/C11 bare-metal expert with explicit
  BSP API whitelist, ban on Arduino/C++/MicroPython/heap/unsafe printf, C
  RobotFile form, conversion guidance for legacy projects and `notes` rules.
- Frontend: `SimulatorLanguage = 'c'`; template/editor/assistant/Flash labels
  **C bare-metal**; editor note documents `static const char ROBOTFILE_YAML[]`;
  legacy `cpp`/`python` localStorage projects blocked with Italian banner and
  **Rigenera dal template C bare-metal** action; no MicroPython/C++ template
  strings.
- Tests: `tests/test_simulator.py` (6 tests) covers all templates C, compile
  success, Arduino/C++/MicroPython/invented-call/heap/missing-main rejection,
  static RobotFile variants, pins/coherence, promotion/ingest/Flash mismatch,
  ESP32_C3/RPI_PICO and dynamic catalog; added
  `test_c_bare_metal_rejects_arduino_cpp_micropython_and_unlisted_calls`.
  `tests/test_assistant.py` (9 tests) adds rejection of Arduino/C++/
  MicroPython proposals and non-`c` schema languages; `tests/test_playbook.py`
  (7 tests) runs C projects through validation/kit/HTML/PDF/storage.
  Frontend `SimulatorPage.test.tsx` 13 tests including legacy C++ and legacy
  MicroPython banners/regeneration from C template. Totals: **211 Python
  tests**, **75 frontend tests in 10 files**; ruff/ESLint/typecheck/build and
  `VITE_BASE_PATH=/device-manager/` build green.
- Docs updated and synced in `Shared/device-manager/`:
  `.docs/analysis/simulator-compatibility-robotfile.md`,
  `.docs/analysis/circuit-simulator.md`, `.docs/analysis/circuit-assistant.md`,
  `.docs/analysis/circuit-playbook.md`,
  `.docs/adr/adr-0010-ai-circuit-assistant.md`, README, this evidence file.
- Real local DeepSeek verification (2026-12-18, key from local git-ignored
  `.env.app.local`, never printed): prompt asking for a red LED + 220 Ω resistor
  on D1/GND in C11 bare-metal with static RobotFile returned HTTP 200, proposal
  `language: "c"`, compile success (3139 bytes), `int main(void)` and
  `static const char ROBOTFILE_YAML[] = "` present, no Arduino/MicroPython
  constructs in code; summary in Italian; no secret exposed.
- **Live deploy verification** (commit `7f3adb5`, bundle
  `index-DLKGkVeM.js` / `index-BG1RuItq.css`): all 6 live templates
  (ESP8266, ESP32_C3, RPI_PICO × 1.0.0/1.1.0) return `language: "c"`, contain
  `static const char ROBOTFILE_YAML[] = "`, `#include "bsp.h"` and
  `int main(void)`, with no `from machine` and description `Template C
  bare-metal`. Live compile ESP8266 1.0.0 with valid circuit → `200 success:true
  language:c`, artifact `simfw-esp8266-1.0.0-c39fbe495ade`, 2846 bytes, no
  diagnostics. Live rejections with Italian line/column diagnostics:
  MicroPython source (`from machine import Pin` + triple-quoted RobotFile) →
  `Sintassi MicroPython non supportata...`; Arduino source (`#include
  <Arduino.h>`, `setup/loop`) → Arduino API error; `language: "cpp"` →
  `Linguaggio firmware non supportato cpp... C11 bare-metal`; C++ `class` in
  `language: "c"` → `Costrutto C++ class non supportato...`. Live bundle
  contains `C bare-metal`, `Rigenera dal template C bare-metal`, `static const
  char ROBOTFILE_YAML[]`, and no `MicroPython`/`Template MicroPython`/
  `"language":"python"` strings. Live promotion of ESP8266 C project →
  `201`, virtual device `34037cdf-8c4b-4c53-a7d8-9ba3d72b40b1`, language `c`,
  compatible/online true; live virtual Flash with comment-updated C code →
  `200`, compile success 2872 bytes, flashed checksum equals compile checksum,
  language `c`. Live Playbook POST with C project `Progetto C bare-metal live`
  → `201` revision 1, language `c`, 6 kit pieces / 7 steps, saved in MagicBox
  RustFS at
  `s3://device-manager-playbooks/device-manager/playbooks/project-progetto-c-bare-metal-live/0001-4ab0b0916f11`.
  `/health` ok; 1 live simulator virtual device (the verified C bench); 0
  devices remain otherwise.


## Widget inspector complete property sheet (2026-12-18)

- Right-hand `WidgetInspector` now always lists **Tutte le proprietà** for the
  selected component: editable fields (Nome widget, Colore LED/capsula, Valore
  resistenza Ω + preset, Tensione, Tipo contatto NA/NC, Colore breadboard,
  Colore scheda) plus read-only Tipo, Identificativo, Posizione X/Y,
  Dimensioni, Rotazione, Scheda/modello template, Pin and Stato pulsante; wire
  inspector also shows Da/A endpoints, Pieghe and Identificativo. Existing
  rotate/reset/delete actions and localStorage persistence unchanged.
- Frontend tests: existing inspector coverage extended to assert every general
  property, 90° rotation updates and reset, board hardware/pins, pushbutton
  state, wire general meta; **75 frontend tests in 10 files** green;
  ESLint/typecheck/build and base-path build green. No backend changes.

- Live verification (commit `9b59540`, bundle `index-ojrt1GJa.js`): bundle contains `Tutte le proprietà`, `Proprietà generali`, `Posizione`, `Dimensioni`, `Rotazione`, `Identificativo`, `modello dal template firmware`, `A riposo`, `Premuto`, `Proprietà generali filo`; `/health` ok.


## Breadboard full pins, ESP8266 30-pin board and flexible wires (2026-12-18)

- Breadboard properties now carry `rows` (2..10) and `columns` (5..63) plus
  `orientation`/`showLabels`; 10×30 = 400 pins (A1..J30 + 100 rail holes),
  10×17 = 270, 10×63 = 730; all holes are visible and individually wireable
  targets; inspector group `Dimensione (R × C)` with presets, derived count,
  grouped pin list and resize confirmation removing only wires on removed holes.
- ESP8266 board exposes complete NodeMCU/LoLin 30-pad pinout (2×15 unique keys
  with GPIO aliases, tooltips, labels and inspector chip list); `3V3`/`GND`
  legacy aliases map to `3V3_1`/`GND1`; backend accepts Dn, GPIO aliases and
  numeric GPIO values.
- Flexible wires: natural cubic sag, Catmull-Rom bends up to 4 on 8 px grid,
  green endpoint handles for drag re-plug with snap ring, dashed + segment
  handles to create/drag bends, keyboard nudging 8/1 px, live wire updates while
  dragging components. Backend validates full breadboard/ESP8266 pins,
  dimension bounds, wire bends max 4 and finite coordinates.
- Tests: 213 Python / 84 frontend in 10 files green; ruff/ESLint/typecheck/build
  and base-path build clean. Docs synced in Shared/device-manager.
- Live verification (commit `80e8587`, bundle `index-ewvY5f2d.js`): bundle
  contains `Dimensione (R × C)`, `Righe (R)`, `Colonne (C)`, `ESP8266EX`,
  `Pin esposti`, `Estremo A`, `Aggiungi piega al segmento`, `sim-wire-snap-ring`
  and `sim-breadboard-caption`; live compile with ESP8266 full 30-pin board,
  10×30 breadboard pins (`T+25`, `B-1`, `A1`, `J30`), LED and 4 bends →
  `200 success:true` with zero diagnostics; live invalid breadboard hole `A99`
  → `success:false` «foro A99 inesistente sulla breadboard»; 5 bends →
  «massimo 4 pieghe»; `/health` ok, 6/6 templates `c`.

- **Assistant expert knowledge (2026-12-18, version `2026-12-18.1`)**:
  `app/assistant/knowledge.py` injects curated electronics, IoT/Device Manager
  and C11 bare-metal expertise after the binding system rules
  (`AGENT_SYSTEM_INSTRUCTIONS`), with `knowledge_version` exposed by
  `GET /api/v1/simulator/assistant/status`. Tests verify all three domains and
  core topics (LED series resistor, common ground, pull-up/down, debounce,
  logic levels, RobotFile, heartbeat, watchdog, volatile, uint32_t, no malloc,
  snprintf, bsp_timer_ticks, rejection of Arduino/MicroPython, no invented
  parts). Suites: 214 Python / 84 frontend green.
- Live verification (`a2161cc`): `GET /api/v1/simulator/assistant/status`
  returns `provider: deepseek`, `model: deepseek-flash`,
  `knowledge_version: 2026-12-18.1`, `ready: false`,
  `api_key_configured: false` (Portainer env still lacks `DEEPSEEK_API_KEY`).


## Firmware mnemonic code and two-fixture catalog cleanup (2026-12-18)

- Migration `0010_firmware_code_fixtures` adds `firmware.code` String(6) NOT
  NULL unique (`uq_firmware_code`, `ix_firmware_code`), trims the catalog to
  exactly 2 hardware (`ESP8266`, `RPI_PICO`) and 2 firmware (`ESP826` for
  ESP8266 1.0.0, `RPICO1` for RPI_PICO 1.0.0; removed ESP32_C3, ESP8266 1.1.0
  and RPI_PICO 1.1.0). Downgrade restores the 0007 fixtures.
- API validates code on create: exactly 6 alphanumeric characters (A-Z/0-9),
  uppercased, unique; errors `invalid_firmware_code` (422) and
  `firmware_code_exists` (409); code immutable on PATCH (422 invalid_request).
- Frontend `/firmware` table has sortable **Codice** column, search includes
  code, form includes required Codice field with maxlength 6/uppercase help;
  responsive 5-column grid; tests cover code column/sorting/search and payload
  uppercase normalization.
- Tests: 214 Python / 85 frontend in 10 files green; ruff/ESLint/typecheck/build
  clean. Live verification recorded after deploy.
- Live verification (`e4d6114`, bundle `index-j8IklaY2.js`):
  `/api/v1/hardware` returns 2 active rows (`ESP8266`, `RPI_PICO`);
  `/api/v1/firmware` returns 2 active rows `ESP826` (`ESP8266`, `1.0.0`) and
  `RPICO1` (`RPI_PICO`, `1.0.0`); bundle contains `firmware-code`, `Codice`,
  `6 caratteri alfanumerici`, `fw-code`, `invalid_firmware_code` and
  `firmware_code_exists`; live POST with bad code → 422 `invalid_firmware_code`;
  live POST with duplicate code `ESP826` → 409 `firmware_code_exists`; counts
  remain 2 hardware / 2 firmware.


## Simulator RUN / STOP control panel (2026-12-18)

- Implemented Rijsbergen spec `.docs/analysis/simulator-run-stop-panel.md` in
  `frontend/src/simulator/SimRunPanel.tsx`, `SimulatorPage.tsx`,
  `CircuitCanvas.tsx`, `SimulatorCodeEditor.tsx` and `styles.css`.
- New `SimRunPanel` always visible in project bar: `Pulsantiera` meta, status LED and
  labels `Pronta` / `In esecuzione` / `In pausa`, monospaced timer `mm:ss`,
  visible `RUN` and `STOP` buttons with icons, native disabled states,
  Italian tooltips, `aria-keyshortcuts`, group name
  `Pulsantiera di simulazione: <stato>` and single polite live region.
- Real-time session model `idle | running | paused` in `SimulatorPage`:
  - RUN from idle compiles/validates the C firmware and wiring via backend
    compile; on success anchors timer to `Date.now()`, resets simulated state,
    opens Console seriale (unless `Apri console all'avvio` disabled), logs
    firmware artifact and announces `Simulazione avviata`. On compile failure
    no session/timer starts; Problemi opens, focus lands on first diagnostic,
    RUN becomes disabled with reason `Correggi i problemi bloccanti`.
  - RUN in pause resumes same timer/state/log without recompiling; RUN while
    running is disabled. STOP (button or Ctrl/Cmd+Shift+Invio) clears timer,
    console and simulated relay/pressed state, returns to project mode, keeps
    circuit/firmware and disables virtual device commands; idempotent.
  - Pause chip freezes timer/interactions (`In pausa`, `Riprendi` with
    `aria-pressed=true`); Ripristina resets timer/state and logs
    `Simulazione ripristinata · tempo 00:00` returning to running.
  - Global shortcuts Ctrl/Cmd+Invio (RUN/resume) and Ctrl/Cmd+Shift+Invio
    (STOP), ignored on repeat; Esc does not stop.
  - While active, editing controls (palette, drag/wire/bend/rotate/delete,
    editor, template/name, `Carica esempio`, compile) are locked; pushbuttons
    work only while running. Virtual device status shows
    `Offline · premi RUN per interagire` / `Online · simulazione in esecuzione`
    / `In pausa · simulazione sospesa`; heartbeat polling, ingest, telemetry,
    relay and command answers require running.
  - Session controls: `Problemi` panel (diagnostics list with first-error
    focus and alert banner) and collapsible `Console seriale` with
    `Apri console all'avvio` checkbox.
- Responsive CSS: project bar 4-column desktop wrapping to two columns
  ≤1100 px and one column ≤680 px; run panel full width ≤900 px with 44 px
  tall buttons max 132 px and visible status/timer; reduced-motion disables
  button transitions.
- Frontend tests added in `SimulatorPage.test.tsx` (6 new tests): initial
  state, RUN compile/timer, pause freeze + resume preserve + reset + stop,
  keyboard shortcuts, compile-failure focus/blocking, virtual device offline
  and paused gating. Suite: 214 Python / **91 frontend in 10 files** green;
  ruff/ESLint/typecheck/build/base-path build clean. Live verification recorded
  after deploy.
- Live verification (`ebbb517`, bundle `index-Ec3dN3IX.js`): live bundle
  contains `run-panel`, `run-button-run`, `run-button-stop`, `Pulsantiera di
  simulazione`, `RUN: avvia o riprendi simulazione`, `STOP: arresta
  simulazione`, `sim-canvas-chip`, `Problemi`, `Apri console all’avvio`,
  `aria-keyshortcuts`, `Control+Shift+Enter` and
  `Simulazione ripristinata`; health endpoint 200.


## MOCK hardware / firmware fixture with single test device (2026-12-18)

- Migration `0011_mock_test_fixture`: adds active hardware `MOCK`, active
  firmware `MOCK01` version `1.0.0`, and exactly one seeded active registry
  device `Device test MOCK` (`hardware_uid mock-test-001`) with RobotFile v1
  descriptor version 1 (telemetry + `set_relay` + `read_sensor`), canonical
  hash/parsed validation and offline `DeviceState`. Downgrade removes device +
  descriptor/state first, then firmware/hardware.
- `tests/test_migrations.py` asserts 3 hardware (`ESP8266`, `RPI_PICO`,
  `MOCK`), 3 firmware (`ESP826`, `RPICO1`, `MOCK01`) all `1.0.0`, exactly one
  MOCK device, descriptor hash/parse compatibility, offline state, and that
  the `MOCK:1.0.0` C template compiles successfully. 214 Python / 91 frontend
  tests green; ruff/ESLint/typecheck/build/base-path build clean.
- Live verification recorded after deploy: hardware 3, firmware 3, device
  `Device test MOCK` present and compatible/offline; `/api/v1/devices` shows
  exactly one MOCK device; simulator template `MOCK:1.0.0` language `c` and
  compile success.
- Live verification (`55dae5d`): hardware 3 (`ESP8266`, `MOCK`, `RPI_PICO`
  active), firmware 3 (`ESP826`/`MOCK01`/`RPICO1`, all `1.0.0` active),
  devices total 2 with exactly one MOCK device `Device test MOCK`
  (`hardware_uid mock-test-001`, hardware `MOCK`, firmware `1.0.0`,
  compatible true, offline, active); its active descriptor version 1 is
  `mock-test-device` with `set_relay` and `read_sensor`; simulator templates
  3 (`MOCK:1.0.0` language `c`, static `ROBOTFILE_YAML`); live compile of
  `MOCK:1.0.0` with one MOCK board returned `success: true` and artifact
  `simfw-mock-1.0.0-dea3c1f01a2d`; `/health` 200. (The pre-existing simulator
  bench device `Banco prova C bare-metal` was left untouched; only one MOCK
  test device exists.)


## Automatic cleanup of legacy Simulator localStorage (2026-12-18)

- Frontend-only change: on Simulator load, `device-manager.simulator.project.v1`
  containing a legacy language (`cpp`/`python`), malformed JSON, invalid shape
  or stale hardware/firmware is removed and regenerated from the active C
  template; valid stored C project is preserved; non-blocking `role="status"`
  notice replaces the blocking legacy banner; no manual **Rigenera** action;
  Compila/Playbook/Flash remain enabled. Selecting a legacy virtual device
  regenerates from the active template as well.
- Tests (`SimulatorPage.test.tsx`): replaced 2 blocking-banner tests with 5
  automatic scenarios (legacy C++, legacy MicroPython, malformed JSON, invalid
  shape, valid project preserved). Legacy test also asserts fetch calls are only
  GET templates/devices/assistant-status, contain no fixture/reset/seed/admin
  URLs and no POST/PUT/PATCH/DELETE, proving backend fixture reset is not
  simulated in UI. Suite **214 Python / 94 frontend tests in 10 files** green;
  ESLint/typecheck/build/`VITE_BASE_PATH=/device-manager/` build clean.
- No backend, DB/migration, infra or Gate P changes.
- Live verification (`92fa6e4`, bundle `index-BKsCMDLd.js`, 437862 bytes):
  live bundle contains `sim-storage-notice` and `rigenerato automaticamente dal
  template attivo`; old `sim-legacy-banner` and `Rigenera dal template` strings
  are absent; `/health` 200; active simulator templates 3. No backend/DB/infra
  changes and no fixture reset executed.


## Feedback Pulsantiera/editor, LED-broker e file progetto (2026-12-18)

- Pulsantiera spostata sopra l’editor firmware con testo esplicativo RUN/STOP;
  in STOP/pausa i pulsanti del circuito non cambiano stato, in RUN commutano.
- Circuito iniziale in serie pulsante→LED: LED spento a riposo, toggle acceso/spento
  in RUN, STOP/Ripristina spengono il LED; a ogni cambio LED in RUN la Console
  seriale mostra `Broker MQTT → topic "sim/led/state" · led value changed : new
  value=<0|1>`.
- Editor multi-file con tab `main.c`, `robotfile.h`, `broker_config.h`, `bsp.h`
  (sola lettura) e `README.md`; modifiche persistite in `project.files`, sorgente
  composto per Compila/Promuovi/Flash/Playbook/Assistente con RobotFile statico e
  configurazione broker senza segreti.
- Test: 3 nuovi test feedback + aggiornamenti esistenti; suite **214 Python / 97
  frontend in 10 file** verde; ESLint/typecheck/build/`VITE_BASE_PATH=/device-manager/`
  puliti. Nessun backend/DB/infra/Gate P toccato; nessun segreto.
- Live verification (`fb4e6f5`, bundle `index-BTKTtwVW.js`, 444889 bytes):
  bundle contains `Broker MQTT`, `sim/led/state`, all five project file names
  (`main.c`, `robotfile.h`, `broker_config.h`, `bsp.h`, `README.md`), `sim-file-tabs`,
  RUN help text `rende il circuito interattivo`; old `sim-legacy-banner` absent;
  `/health` 200. No backend/DB/infra changes.


## Feedback Pulsantiera sotto board, LED toggle, connessione e invio broker (2026-12-18)

- Pulsantiera spostata dentro `.sim-canvas-column`, immediatamente sotto la board
  canvas (`belowCanvas`) e prima del suggerimento; stato MQTT visibile nella
  pulsantiera.
- Migrazione automatica del vecchio circuito di prova salvato (LED diretto su 3V3,
  pulsante su D1/GND): viene riscritto in serie pulsante→LED, resta spento a riposo
  e commuta in RUN; `broker_config.h`/`README.md` legacy aggiornati a host
  `magicbox.local`, porta TLS `8883`, topic
  `magicbox/devices/serra-intelligente/events`, payload
  `led value changed: new value=<0|1>`.
- RUN mostra in Console seriale `MQTT: connesso a mqtt broker magicbox.local:8883
  (TLS)` e stato `MQTT connesso`; ogni cambio LED mostra
  `Invio messaggio al broker MQTT → topic "magicbox/devices/serra-intelligente/events"`
  e `MQTT PUBLISH → payload: "led value changed: new value=<0|1>"`; pausa/STOP non
  inviano nulla, STOP spegne LED e mostra `MQTT non connesso`.
- Test: nuovo test migrazione vecchio circuito + broker config; aggiornati test
  posizione sotto board e log broker. Suite **214 Python / 98 frontend in 10 file**
  verde; ESLint/typecheck/build/base-path/ruff/format puliti; sorgente composto
  verificato compilabile su ESP8266/RPI_PICO/MOCK. Nessun backend/DB/infra/Gate P
  toccato; nessun segreto.
- Live verification (`a16c7a4`, bundle `index-CkKisy9e.js`, 447495 bytes):
  bundle contains `magicbox.local:8883`,
  `magicbox/devices/serra-intelligente/events`, `connesso a mqtt broker`,
  `Invio messaggio al broker MQTT`, `MQTT non connesso`, `sim-file-tabs`;
  `/health` 200. Old `sim/led/state` survives only as legacy migration marker
  for stored broker config, not as active broker topic. No backend/DB/infra
  changes.


## Trascinamento breadboard con componenti collegati (2026-12-18)

- Trascinando la breadboard si muovono con essa i componenti collegati ai suoi pin
  (direttamente o tramite altri componenti non-board), mentre le board restano
  ferme; i fili interni traslano anche le pieghe, quelli esterni seguono gli
  endpoint.
- Test: unit test `breadboardMoveGroupIds` + test UI drag breadboard con verifica
  posizioni di breadboard/resistenza/LED/pulsante, board invariata e pieghe;
  suite **214 Python / 100 frontend in 10 file** verde; ESLint/typecheck/build/
  `VITE_BASE_PATH=/device-manager/` puliti. Nessun backend/DB/infra/Gate P toccato.
- Live verification (`250b833`, bundle `index-DGtdgBMo.js`, 448655 bytes):
  bundle updated and served (previous `index-CkKisy9e.js` no longer referenced);
  `/health` 200. No backend/DB/infra changes.


## Resistenza reale con bande colore (2026-12-18)

- Sostituito il simbolo a zigzag con resistore assiale reale: terminali metallici,
  corpo nocciola con luci/ombre e 4 bande colore calcolate dal valore ohm
  (`resistorColorBands`: 220 Ω rosso-rosso-marrone-oro; 330 Ω
  arancione-arancione-marrone-oro; 1 kΩ marrone-nero-rosso-oro). Palette,
  ispettore (riepilogo bande con pallini) e aria-label aggiornati; bande dinamiche
  al cambio valore/preset.
- Test: nuovo unit test codice colori + asserzioni UI su corpo reale, bande,
  aggiornamento a 330 Ω/1 kΩ e inspector. Suite **214 Python / 101 frontend in
  10 file** verde; ESLint/typecheck/build/base-path puliti. Nessun backend/DB/
  infra/Gate P toccato.
- Live verification (`efaa41d`, bundle `index-7BE9LJ4U.js`, 450877 bytes):
  bundle contains `data-resistor-band`, body colour `#d8b56f` and inspector
  readout `Bande colore (4 bande`; previous `index-DGtdgBMo.js` no longer
  referenced; `/health` 200. No backend/DB/infra changes.


## Collegamento fili diretto senza modalità (2026-12-18)

- Rimossa la coppia di pulsanti `Seleziona` / `Collega fili`; i pin sono sempre
  collegabili con drag pin→pin magnetico (anteprima tratteggiata, snap ring ed
  etichetta entro 28 px mondo), hover ring vicino ai pin, clic su due pin ancora
  supportato. Su componenti/board il drag vicino a un proprio pin avvia il filo;
  il corpo trascina il componente (breadboard invariata).
- Test: suite **214 Python / 103 frontend in 10 file** verde; ESLint/typecheck/
  build/base-path/ruff puliti. Nessun backend/DB/infra/Gate P toccato.
- Live verification (`ecad513`, bundle `index-DUuqy0BQ.js`, 452183 bytes):
  bundle no longer contains `Collega fili` / `Seleziona` mode buttons and
  includes `sim-port-focus-ring` plus updated direct-pin hint; previous
  `index-7BE9LJ4U.js` no longer referenced; `/health` 200. No backend/DB/infra
  changes.


## Circuito di esempio riordinato e ripristino automatico (2026-12-18)

- Nuovo layout compatto series: board a sinistra, resistenza/pulsante/LED in riga
  sopra la breadboard, ritorno LED→T-15→T-1→GND3; nessun incrocio diagonale,
  parti non sovrapposte. Unione delle reti 3V3/GND ripetute della board nel
  solver; fili renderizzati sopra breadboard/componenti. Migrazione automatica
  dei vecchi circuiti starter spaziati (legacy e serie precedente) con extra
  preservati; custom spostati intatti; Carica esempio aggiornato.
- Test: **214 Python / 105 frontend in 10 file** verdi; ESLint/typecheck/build/
  base-path/ruff/format puliti. Nessun backend/DB/infra/Gate P toccato.
- Live verification (`427742a`, bundle `index-UFpsk8g4.js`, 454133 bytes):
  bundle contains breadboard rail endpoints `T-15`, board `GND3` and reset
  tooltip `Ripristina il circuito di esempio`; previous `index-DUuqy0BQ.js` no
  longer referenced; `/health` 200. No backend/DB/infra changes.


## Anagrafiche: CRUD completo, codice firmware in prima colonna e ZIP boilerplate (2026-12-18)

- Backend: `DELETE /api/v1/hardware/{id}` e `DELETE /api/v1/firmware/{id}`
  (204 se non referenziati; 409 `hardware_in_use` / `firmware_in_use` con
  conteggi e invito a disattivare, nessuna cancellazione a cascata; 404 se
  assenti). Nuovo `GET /api/v1/firmware/{id}/boilerplate`: ZIP deterministico
  `application/zip`, `Content-Disposition: attachment; filename="boilerplate-<CODE>-<VERSION>.zip"`,
  `Cache-Control: no-store`; 19 file con firmware C11 bare-metal (`src/` e
  `include/`, `ROBOTFILE_YAML` statico generato per hardware/codice/versione),
  Makefile multi-hardware con `help` predefinito e target `build`/`flash`/`clean`
  per ESP8266, RPI_PICO e MOCK, `AGENTS.md`, `.agents/skills/`, `.docs/` e
  `README.md`; nessun placeholder o segreto, solo `magicbox.local`.
- Frontend: CRUD inline su Hardware e Firmware (creazione, modifica con identità
  immutabile e guardia modifiche non salvate, eliminazione con alertdialog e
  focus su Annulla, 409 con azione «Disattiva invece», switch di stato nella
  riga); Firmware con colonna `Codice` in prima posizione e ordinamento
  predefinito crescente, poi Hardware/Versione/Descrizione/Attivo/Azioni;
  azione per riga «Scarica Boilerplate» con stato occupato, download blob,
  toast di successo e toast di errore con Riprova; form con `Codice` come primo
  campo e allineamento superiore dei campi (`align-items: start`).
- Test: **218 Python / 113 frontend in 10 file** verdi; Ruff check/format,
  ESLint, typecheck, build e build con `VITE_BASE_PATH=/device-manager/`
  puliti. Test interrogativi resi deterministici attendendo il salvataggio del
  progetto simulatore dopo il caricamento asincrono (risolve il fallimento
  CI/Jenkins del test elastic wire sul conteggio fili).
- Deploy: il primo build Jenkins (#99) è fallito sul test frontend raced;
  corretto con `20e24ee` e ridistribuito. Live verification: bundle
  `index-CAEaRSed.js` (473.18 kB) e CSS `index-DKEfA_xF.css` serviti,
  `/health` 200; bundle contiene «Scarica Boilerplate», «Preparazione»,
  «Eliminare hardware/firmware», «Disattiva invece», «Modifica firmware»,
  «Codice immutabile.». Endpoint live `GET .../boilerplate` per ESP826 restituisce
  19 file, header ZIP corretti, `make help` pulito, `make -n flash
  HW=ESP8266|RPI_PICO` contiene esptool/write_flash ed elf2uf2/picotool.
  Smoke CRUD live: creazione/modifica/disattivazione/eliminazione di hardware e
  firmware temporanei, download ZIP con sostituzioni, cleanup completo; 409
  senza cascata sui fixture ESP826/ESP8266 verificati, catalogo finale 3
  hardware e 3 firmware intatto. Nessun backend/DB/infra/Gate P oltre al
  deploy applicativo; M1/M2 restano test-lab.


## Plan location, milestone reconciliation and hardening live check (2026-12-18)

- Implementation plan is only at `.docs/analysis/implementation-plan.md` (v1.6);
  the stale root copy `implementation-plan.md` was removed in `2184f01`,
  README/AGENTS/cross-references point to `.docs/analysis/`. There is no
  separate Milestone 0: M1 and M2 are 10/10 checked; M3 is 6/9 checked with only
  M3-US-04 (Gate P), M3-US-05 (M3-SEC-08 residual) and M3-US-09 (final sign-off)
  open. Closure checklist updated to v1.1 and M3 security review status aligned.
- Live behind Kong (`https://magicbox.local/device-manager`, bundle
  `index-CAEaRSed.js`): chunked 70 KB POST
  `/api/v1/ops/dlq/requeue` -> `413 payload_too_large`; small chunked POST ->
  `200 {"requeued":0}`; POST without `X-Device-Manager-CSRF` -> `403
  csrf_validation_failed`; `/health` 200. These verify M3-SEC-01/04/06 app-level
  hardening on the deployed image; Gate P, origin isolation, SEC-08, TLS and
  QA/owner sign-off remain open production items.
- Live catalog/device state re-checked: 3 hardware (`ESP8266`, `MOCK`,
  `RPI_PICO`), 3 firmware (`ESP826`, `MOCK01`, `RPICO1`), 2 registry devices
  (`Device test MOCK`, `Banco prova C bare-metal`), 1 simulator virtual device;
  temporary CRUD smoke rows cleaned up.
