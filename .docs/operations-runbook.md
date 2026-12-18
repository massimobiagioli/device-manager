# Device Manager — Operations Runbook (v1 / M3)

Secrets live only in the Ansible vault, Portainer environment or git-ignored
files. Never paste secrets into tickets, chat or docs. All commands below use
`https://magicbox.local/device-manager` behind Kong.

## 1. Authentication and access

- **Single-user console (no login):** HTTP Basic is removed and banned for the
  console. The app never sends `WWW-Authenticate` or a `401` login challenge,
  and any old `API_AUTH_*` env in Portainer is ignored. Open
  `https://magicbox.local/device-manager/` directly; the console, `/docs`,
  `/api/v1/**` and `/ops/**` are served on the LAN behind Kong without
  credentials.
- If operator authentication is needed later, it must be an in-app branded,
  accessible login screen (SPA) or Kong SSO; never browser HTTP Basic.
- CLI:
  ```bash
  curl https://magicbox.local/device-manager/api/v1/devices
  ```
- **CSRF protection (always enabled):** every state-changing request
  (`POST`/`PUT`/`PATCH`/`DELETE`) must carry `X-Device-Manager-CSRF: 1` and
  must not send a cross-origin `Origin` or `Sec-Fetch-Site` (`cross-site`/
  `same-site` is rejected with `403 cross_origin_rejected`; missing/wrong
  header is `403 csrf_validation_failed`). The web console adds the header
  automatically; curl/API clients must add it (all write examples below
  include `-H 'X-Device-Manager-CSRF: 1'`).
- To verify health: `curl -s https://magicbox.local/device-manager/health`
  returns `status: ok`, database/queue checks and worker heartbeat (no auth
  block).

## 2. Onboard a device

1. Confirm Gate P / production scope: **real devices and real actuators are
   NO-GO** until broker per-device isolation/mTLS and security sign-off are
   recorded. Use fake devices in the test lab for now.
2. Provision enrollment credentials from the vault (`dm-enroll` test user in M3
   test scope); never commit them.
3. Device publishes `enroll` on `dm/v1/enroll` with `hardware_uid` and a valid
   RobotFile v1; server replies on `dm/v1/enroll/{hardware_uid}/reply` with
   `device_id` and `device_token` (stored only hashed server-side).
4. Device includes `device_token` on subsequent uplinks (register, heartbeat,
   channel data, command ack/result). With `REQUIRE_DEVICE_TOKEN=true` missing or
   wrong tokens are rejected `unauthorized`.
5. Verify in the console `/devices` or API; heartbeat makes the device online.
6. Fake-device test example:
   ```bash
   uv run python -m app.fake_device normal \
     --robotfile examples/robotfile.example.yaml \
     --state-file "$HOME/.local/share/fake-device/state.json" \
     --allow-test-broker --heartbeat-count 2 --channel-count 4
   ```

### Real-device onboarding under Gate P (infra-owned, NO-GO until PASS)

Real devices, actuators and production remain NO-GO until the Gate P closure
plan (`.docs/analysis/gate-p-closure-plan.md`) is implemented and verified.
When infra enables it, use per-device identities instead of the shared test
users:

1. Provision a one-time enrollment MQTT user `dm-enroll-<hardware_uid>` in the
   vault, scoped to publish `dm/v1/enroll` and read only
   `dm/v1/enroll/<hardware_uid>/reply`; never reuse `dm-enroll`.
2. After enrollment, remove the bootstrap user and provision the runtime user
   `dm-dev-<device_id>` with a unique vault password and topic permissions for
   only `dm/v1/<device_id>/up/#` (write) and `dm/v1/<device_id>/down/#` (read),
   scoped subscription queue permissions, and client ID bound to the device.
3. Deliver MQTT credentials and the device token out-of-band; never paste them
   in chat/docs/tickets. Store only the token hash server-side.
4. On disable, decommission or token-compromise rotation: disable the device in
   the console/API, rotate the app token, revoke/rotate the device MQTT user,
   and remove its subscription queues; verify no further uplinks are accepted.
5. Record the Gate P verification matrix results and security/owner sign-off in
   `.docs/m3-test-evidence.md` before first real-device traffic.

## 3. Dashboards (Grafana)

- Dashboards: `dashboards/overview.json`, `messages.json`, `commands.json`;
  provisioning examples in `dashboards/provisioning/` and `dashboards/README.md`.
- Infra owner mounts/copies them into Grafana and sets datasource environment
  variables from the vault (`DM_DB_HOST`, `DM_DB_PORT`, `DM_DB_NAME`,
  `DM_DB_READER_USER`, `DM_DB_READER_PASSWORD`); use a read-only DB role.
- Read: Overview for fleet/online/DLQ, Messages for day/month/year volume
  (rollups), Commands for outcomes/latency/backlog.
- Rollup jobs run in the worker every 5 minutes; data can lag up to 5 minutes.
  Daily/monthly/yearly volume uses `message_rollup_hourly` (2-year retention).

## 4. Disable / enable a device

- Console: Device detail → disable/enable. API:
  ```bash
  curl -X PATCH \
    -H 'X-Device-Manager-CSRF: 1' -H 'Content-Type: application/json' \
    -d '{"status":"disabled"}' \
    https://magicbox.local/device-manager/api/v1/devices/<device_id>
  ```
- Disabled devices are never online, reject commands (`409 device_disabled`),
  and reject uplinks (`device_disabled`). Re-enable sets them offline until a
  fresh valid contact arrives.

## 5. Rotate a device token (recovery)

Use when a token is lost/compromised or a device is reprovisioned:

```bash
curl -X POST \
  -H 'X-Device-Manager-CSRF: 1' \
  https://magicbox.local/device-manager/api/v1/devices/<device_id>/rotate-token
```

- Response contains `device_token` once (`Cache-Control: no-store`); store it
  on the device out-of-band, then update local device state. The old token is
  invalid immediately; the hash and `rotated_at` are stored server-side.
- Token never appears in logs, list/detail API or message rows.

## 6. Dead-letter queue (DLQ)

- Inspect: `GET /api/v1/ops/dlq?limit=20` shows `depth` and
  message summaries (`routing_key`, headers, size, message_id); inspecting does
  not remove messages.
- Requeue: `POST /api/v1/ops/dlq/requeue?max_messages=10` (`X-Device-Manager-CSRF: 1`
  required) republishes messages to `dm.ingest` with retry count
  reset and acks them in `dm.ingest.dlq`:
  ```bash
  curl -X POST \
    -H 'X-Device-Manager-CSRF: 1' \
    'https://magicbox.local/device-manager/api/v1/ops/dlq/requeue?max_messages=10'
  ```
- When to requeue: transient infrastructure failures (DB/broker outage, deploy
  restart) after the cause is fixed. Do **not** requeue poison payloads/invalid
  RobotFiles or code bugs: inspect `x-dm-dlq-reason`/`x-dm-last-error`, fix the
  firmware/schema or application bug first.

## 7. Failed / timed-out commands and explicit retry

- Failed/timeout commands are terminal and never retried automatically.
- Console command detail shows **Riprova comando** for failed/timeout; it creates
  a new `command_id` linked via `retry_of_id` and keeps the original for audit.
- API: `POST /api/v1/commands/<command_id>/retry` (`X-Device-Manager-CSRF: 1`
  header required) returns `202` with the new `command_id`;
  `409 command_not_retryable` for non-terminal/succeeded; device must be online
  and active, params are validated against the active descriptor.
- Use explicit retry when the device is healthy and the failure was transient;
  fix firmware/descriptor for recurring failures.
- Dispatcher retries MQTT publish at most `COMMAND_DISPATCH_MAX_ATTEMPTS` (3)
  with short backoff, then marks the command `failed` (no infinite hot loop).

## 8. Logs and troubleshooting (Loki/Alloy)

Logs are JSON on stdout; events carry `event`, `message_id`/`command_id` and
`device_id` (no token/secrets). Useful Loki queries:

- Rejected uplinks: `{container="device-manager-worker"} | json | event="message_rejected"`
- Rate limited: `{container="device-manager-worker"} | json | error_code="rate_limited"`
- DLQ: `| json | event="message_dlq"` or `event="dlq_requeued"`
- Command lifecycle: `| json | command_id="<id>"` or `event=~"command_(created|sent|ack_handled|result_handled|timeout|retry_created|dispatch_failed)"`
- Worker errors/reconnect: `event=~"worker_queue_error|consumer_callback_error"`

Checks:

| Symptom | Check / action |
|---------|----------------|
| `401` on console/API | Should not occur: HTTP Basic is removed/banned. Check reverse proxy/Kong or stale container image; never reintroduce HTTP Basic |
| `403 csrf_validation_failed` / `cross_origin_rejected` | Send `X-Device-Manager-CSRF: 1`; use same-origin console or API client without cross-site Origin/Sec-Fetch-Site |
| Device online=false after re-enable | Expected until a fresh heartbeat/channel message; then becomes online |
| Commands stay pending | Check worker health (`/health` worker.alive), `dm.commands` consumer via RabbitMQ, worker logs for `command_dispatch_retry`/`command_dispatch_failed`; bounded retries mark failed |
| Uplinks rejected `unauthorized` | Device token missing/stale after rotation; provision token returned by rotate-token and restart device |
| Excess uplinks/enrollments are acked/dropped | `rate_limited` in worker logs; device limit uses only authenticated tokens; enrollment has per-hardware_uid + global limits; adjust `INGEST_RATE_LIMIT_*`/`ENROLL_*` only with capacity review |
| Oversized write body, chunked or declared | `413 payload_too_large`; configure `MAX_REQUEST_BODY_BYTES` and/or Kong client body limit |
| DLQ growing | Inspect reason via `/api/v1/ops/dlq`; fix cause; requeue with `POST /api/v1/ops/dlq/requeue` |
| Rollup/Grafana lag | Worker rollup runs every 5 min; check worker logs `message_rollups_recomputed`; dashboards default UTC |
| Broker credentials missing | App/worker fail closed (`/health` queue error, worker reconnect logs); restore env from vault, never use guest |
| Assistant `ready: false` / `assistant_api_key_missing` | Check `/api/v1/simulator/assistant/status`; set `DEEPSEEK_API_KEY` in the Portainer stack environment and ensure it is mapped in `deploy/stack.yml` (`x-app-environment`), then redeploy. A value only in a local `.env` never reaches the container |
| Playbook S3 errors (`NoSuchBucket`, `AccessDenied`) | Check `PLAYBOOK_STORAGE_BACKEND=s3` and `PLAYBOOK_S3_ACCESS_KEY`/`PLAYBOOK_S3_SECRET_KEY` in the Portainer stack env and compose mapping; credentials must stay scoped to bucket `device-manager-playbooks` prefix `device-manager/playbooks` |

## 9. Configuration reference (M3 additions)

`CSRF_HEADER_NAME`, `CSRF_HEADER_VALUE` (always enforced on unsafe methods),
`REQUIRE_DEVICE_TOKEN`, `INGEST_RATE_LIMIT_PER_SECOND`, `INGEST_RATE_LIMIT_BURST`,
`RATE_LIMIT_MAX_BUCKETS`, `ENROLL_RATE_LIMIT_PER_SECOND`, `ENROLL_RATE_LIMIT_BURST`,
`ENROLL_GLOBAL_RATE_LIMIT_PER_SECOND`, `ENROLL_GLOBAL_RATE_LIMIT_BURST`,
`ROLLUP_INTERVAL_S`, `ROLLUP_LOOKBACK_HOURS`, `FLEET_SAMPLE_INTERVAL_S`,
`RETENTION_INTERVAL_S`, `RAW_MESSAGE_RETENTION_DAYS`,
`ROLLUP_RETENTION_DAYS`, `FLEET_SAMPLE_RETENTION_DAYS`,
`COMMAND_RETENTION_DAYS`, `COMMAND_DISPATCH_MAX_ATTEMPTS`,
`COMMAND_DISPATCH_BACKOFF_S`, `DLQ_REQUEUE_MAX_MESSAGES`.

Runtime wiring (Portainer stack env -> `deploy/stack.yml` `x-app-environment`):
`DATABASE_URL`, `QUEUE_USERNAME`, `QUEUE_PASSWORD`, `MQTT_USERNAME`,
`MQTT_PASSWORD`, `DEEPSEEK_API_KEY` are mandatory and checked by Jenkins
Verify; when `PLAYBOOK_STORAGE_BACKEND=s3`, `PLAYBOOK_S3_ACCESS_KEY` and
`PLAYBOOK_S3_SECRET_KEY` are checked too. `PLAYBOOK_STORAGE_BACKEND`, `PLAYBOOK_S3_ENDPOINT`,
`PLAYBOOK_S3_REGION`, `PLAYBOOK_S3_BUCKET`, `PLAYBOOK_S3_PREFIX`,
`PLAYBOOK_S3_CA_PATH`, `PLAYBOOK_S3_PATH_STYLE` and
`PLAYBOOK_S3_AUTO_CREATE_BUCKET` configure RustFS. Never commit values; see
`.env.example`.

## 10. v1 limitations / NO-GO gates

- Default single-user console has no login (owner decision); HTTP Basic is
  removed and banned. No per-user RBAC screens in v1; future auth must be SPA
  login or Kong SSO.
- Per-device broker ACLs/mTLS and credential rotation for real hardware remain
  Gate P; no real devices/actuators/production traffic until closed and signed.
- Optional Prometheus `/metrics` and Grafana alert rules are deferred
  (ADR-0004); dashboards and `/health` are the v1 monitoring path.
- Branch CI frontend checks depend on the shared Jenkins template; main builds
  run them in the frontend build stage.
