# Recent messages payload collapse

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner screenshot feedback.

## Feedback

The device detail "Messaggi recenti" table rendered the full JSON payload of
every message inline, so a single registration/enrollment payload produced a
very tall row and made the table hard to scan.

## Change

- Each payload/error cell uses a native `<details>` disclosure, collapsed by
  default, using the shared `MessageDetails` component.
- Collapsed summary shows a compact single-line preview:
  - enrollment: `hardware_uid · robotfile name`;
  - heartbeat: `uptime N s · firmware X`;
  - generic object/array: up to three `key: value` pairs plus `+N campi`;
  - error rows show the error text with error styling.
- Expanding shows the error (if any) and pretty-printed JSON in a labelled,
  focusable region capped at 280 px height with its own scrollbar, so tall
  payloads never blow up the table.
- Accessibility: native summary keyboard toggle (44 px target), visible focus
  ring, labelled payload region (`Payload JSON di <tipo> del <data>`), screen
  reader status for expanded/collapsed state from `<details>`, reduced-motion
  safe chevron. Table columns use fixed proportions and single-line ellipsis
  previews.
- No backend, API contract, infra or deploy changes.

## Verification

- `DevicePage.test.tsx`: collapsed summaries for heartbeat/enrollment, error
  preview, default `open === false`, click expands formatted payload region,
  error text shown on expansion.
- Frontend suite: **23 tests in 6 files**, eslint/typecheck/build (including
  `VITE_BASE_PATH=/device-manager/`) green. Backend unchanged (162 tests).

## Live verification

- Commit `0a9af26` auto-deployed (Jenkins/Portainer); live console `200`.
- New bundle `index-CxrzY3yI.js` / `index-DDxcXA_-.css` contains
  `message-details-summary`, `message-preview`, `Dettagli`, `Payload JSON`,
  `Oggetto vuoto` and the collapsible detail styles.
- Live `GET /api/v1/devices/<id>/messages?limit=5` returns 7 messages with
  payloads (channel_data, command_result, command_ack); payloads stay collapsed
  per row in the UI and expand on demand.
