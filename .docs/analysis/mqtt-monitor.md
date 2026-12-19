# MQTT monitor widget — implementation notes

Requirement: owner seq5537 / task `880d3658-64f5-43aa-8d95-ff32559d318d`.
Spec: `ui-ux-mqtt-monitor.md` (Rijsbergen design/prototype `prototypes/mqtt-monitor.html`).
Implemented by Rep: backend event log + REST/SSE API + shared React terminal in
Devices list and Device detail.

## Backend

- **Append-only event log**: model `MqttEvent` (`mqtt_events`) and migration
  `0013_mqtt_events` with `device_id` (nullable FK `devices.id` ON DELETE
  CASCADE), `direction` (`in`/`out`, check constraint), `topic`, `kind`,
  `channel`, `payload` JSON, `outcome` (`ok`/`rejected`/`sent`/`failed`, check
  constraint), `error`, `message_id`, `command_id`, `recorded_at` and indexes
  `(device_id, id)`, `recorded_at`, unique partial guards for inbound
  `(device_id, message_id, direction='in')` and outbound command
  `(command_id, direction='out', kind)`.
  Backfill: existing `messages` → `in`, existing `commands` → `out`/`command`/
  `sent`, payload/error sanitized; no fabricated historical acks. Downgrade
  drops the table/indexes cleanly.
- **Write points**: inbound accepted/rejected envelopes from registry
  (enroll/register/heartbeat), channel data and command events (`command_ack`,
  `command_result`) append `in` rows in the same transaction as the existing
  `Message`; duplicate deliveries do not duplicate rows. Unknown-device
  rejections are logged with `device_id = NULL` (not visible in device
  monitors). Worker enrollment/registration acknowledgements append `out`
  rows (`enroll_ack`, `register_ack`) with `sent` only after publish success and
  `failed` with sanitized error on publish failure; retries update the same
  event. Command dispatcher appends `out`/`command` `sent` only after publish
  succeeds; publish failures append/update `failed` and retry updates the same
  row to `sent`. Virtual devices use the same services/log.
- **Redaction**: `app/mqtt_monitor.py` recursively masks keys containing
  `password`, `token`, `secret`, `authorization`, `credential`; omits
  `robotfile` blobs as `…[RobotFile omesso]`; truncates long strings/lists/
  dicts and payloads over 32 KiB with explicit `…`/`_truncated` markers; errors
  are flattened to `code: message (path)` and sanitized. Enroll ack tokens are
  stored as `********`, never raw.
- **REST history**: `GET /api/v1/devices/{id}/mqtt-monitor?limit=200&before_id=`
  (limit 1..500, 404 `device_not_found`), returns ascending `items` with
  string event id, direction, topic, kind, channel, payload, outcome, error,
  message_id, command_id, ISO UTC `recorded_at`, plus `has_more` (queries newest
  `limit+1` and reverses).
- **SSE stream**: `GET /api/v1/devices/{id}/mqtt-monitor/stream?after_id=`
  accepts `Last-Event-ID` too; 404 unknown device; `text/event-stream`,
  `Cache-Control: no-cache`, `X-Accel-Buffering: no`; sends `retry: 3000`,
  replays latest 500 events with `id > cursor` (ascending), or tails new events
  only when no cursor is supplied; emits `id`/`event: mqtt`/`data: JSON`;
  heartbeat `: ping` every 15s; polls latest 500 rows every 500ms per open
  stream; exits cleanly on client disconnect or device deletion.
- **Tests** (`tests/test_mqtt_monitor.py`, `tests/test_migrations.py`): inbound/
  outbound directories, accepted + rejected channel payloads, redaction of
  secrets and nested keys, pagination `limit`/`before_id`/`has_more`, unknown
  device 404, SSE headers/replay/live tail/cursor, failed publish logging and
  retry update, enroll ack failure, unknown-device rejection with NULL device,
  migration 0013 backfill/redaction/indexes/downgrade/re-upgrade.

## Frontend

- **Shared terminal** `components/MqttMonitor.tsx` + hook
  `hooks/useMqttMonitor.ts`: black `#000` background, green `#4dff66` monospace
  AS/400 text, dim `#24b84a`, bright `#b8ffc5`, amber `#ffd166` errors; title
  bar `MQTT MONITOR` + hardware · device code + text state (`CONNESSIONE…`,
  `LIVE`, `RICONNESSIONE…`, `IN PAUSA`, `OFFLINE`).
- **Controls**: `TUTTI`/`IN`/`OUT` filters (`aria-pressed`, local), `PAUSA
  FLUSSO` buffers up to 250 events and shows `RIPRENDI (n)`, `PULISCI` clears
  local view/buffer, `SCARICA LOG` downloads `mqtt-monitor-<code>.log` (visible
  filtered entries, UTF-8) and shows toast `Log MQTT scaricato`; legend shows
  count and meanings; `Carica precedenti` uses `before_id` and preserves scroll;
  `↓ Torna ai messaggi più recenti` appears when scrolled up; follow-tail only
  snaps when within 34 px of bottom.
- **Stream lifecycle**: history REST load (latest 200) then SSE with cursor
  `after_id=<last id>`; dedupe by event id across history/replay/live; max 500
  in memory; abort on collapse/unmount/device change; manual reconnect
  (1s/2s/… up to 10s) with replay from last id; after 3 failures show error bar
  `Connessione al flusso interrotta. Riconnessione automatica…` + `Riprova`;
  fallback REST polling every 3s when `EventSource` is unavailable; device 404
  shows `Dispositivo non trovato.` and stops.
- **Devices list**: shared `DataTable` gained opt-in `isRowExpanded` /
  `renderExpandedRow`; every row shows `MQTT monitor` button with rotating
  chevron, `aria-expanded`/`aria-controls` under device name/code; only one row
  open at a time; changing filters/search/sort/pagination/removal closes the
  monitor and aborts the stream; mobile keeps the terminal sticky/readable in
  the horizontally scrollable table.
- **Device detail**: collapsed-by-default accordion `MQTT monitor` + meta `Tutti
  i messaggi IN/OUT del dispositivo in tempo reale`, pill `Mostra flusso` /
  `Nascondi flusso`, `aria-expanded`/`aria-controls`, body `hidden` when
  closed; `Esc` while focus is inside closes and returns focus to the summary;
  messages retained in memory, reopen reconnects from last event id; existing
  `Messaggi recenti` panel untouched.
- **Accessibility**: native buttons, `role="log"` with tabIndex 0 and aria-label
  per device, single polite `role="status"` state, error entries carry `ERR` and
  `rejected`/`failed` text plus amber error text, OUT underlined and text label,
  40px controls on mobile, reduced-motion rules.
- **Tests** (`MqttMonitor.test.tsx`, `MqttMonitorIntegration.test.tsx`): initial
  history/SSE cursor, IN/OUT filters, rejected ERR display, dedupe, pause buffer
  and resume, clear, download/toast, 3-failure error bar + Riprova replay,
  polling fallback, device-not-found; DevicesPage single-open accordion, stream
  abort on switch/close/filter; DevicePage collapsed initial/no fetch, open
  stream, Esc close+focus, reopen cursor no duplicate.

## Verification

- **229 Python tests** and **155 frontend tests in 14 files** green; Ruff,
  ESLint, typecheck, build and `VITE_BASE_PATH=/device-manager/` build clean.
- **Live verification (commit `53d04be`, bundle `index-DE_Kt6U4.js`
  532.033 byte, CSS `index-BsoQutlM.css` 73.533 byte, `/health` 200)**:
  migration 0013 applied on startup; both live devices `GET
  /api/v1/devices/{id}/mqtt-monitor` return 200 (`Device test MOCK` empty with
  `has_more:false`, virtual `Banco prova C bare-metal` has backfilled `enroll` +
  `heartbeat` events). Live SSE through Kong: opening stream with `after_id=3`
  then posting a real simulator heartbeat `uptime_s=55` delivered `id: 4` /
  `event: mqtt` within 2 s without buffering; replay with `after_id=0` returned
  ids 1–4; replay with `Last-Event-ID: 2` returned ids 3–4; unknown device
  stream → 404 `device_not_found`. Live IN/OUT flow: accepted `channel_data`
  id5, rejected `channel_data` id6 with fake `password`/`access_token` masked as
  `********` and no secret in response, command `set_relay` dispatched by the
  real worker as `id 7 OUT command sent`, then simulated `command_ack` id8 and
  `command_result` id9 `IN`; history shows both directions and kinds
  `channel_data`, `command`, `command_ack`, `command_result`, `enroll`,
  `heartbeat`. Live bundle contains `MQTT MONITOR`, `MQTT monitor`, `Mostra
  flusso`, `Nascondi flusso`, `PAUSA FLUSSO`, `RIPRENDI`, `Carica precedenti`,
  `Torna ai messaggi più recenti`, `Log MQTT scaricato`; live CSS contains
  `--terminal-bg:#000`, `#4dff66`, `#24b84a`, `#b8ffc5`, `#ffd166` and terminal
  layout classes.
- **Not covered**: real-browser visual measurement at 1280/1024/768/390 on
  `magicbox.local` (local browser rejects the MagicBox certificate); DOM tests,
  responsive CSS rules, prototype measurements and live bundle/CSS checks are
  green.
