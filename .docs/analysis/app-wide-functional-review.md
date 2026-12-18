# App-wide functional review — command safety and console defects

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner report and full-app review request.

## Reported defect

An incompatible device (`greenhouse-thermostat`, legacy `esp32` / `1.0.0`,
disabled by compatibility reconciliation) still displayed an unlocked
`Invia comando` panel with the command selector, an unstyled native checkbox
for the boolean `on` parameter and an active `Prepara comando` button. The
backend would have rejected the command with 409; the UI should never let the
operator prepare and confirm an action that cannot succeed.

## Review scope and corrections

| # | Area | Finding | Correction |
|---|------|---------|------------|
| 1 | Device detail / Command page | Command form and retry actions stayed unlocked for incompatible, disabled and offline devices; history link invited sending a command. | Shared `deviceCommandBlockReason`/`commandBlockMessage` helper gates the form, selector, submit button and history shortcut on DevicePage and the new-command/retry actions on CommandPage. Each blocked state shows a specific Italian reason; retry confirmation closes if the device becomes unavailable; status-change confirmation closes on status/compatibility changes and cannot submit while incompatible. |
| 2 | Device detail warnings | Incompatible + disabled devices showed two overlapping warning banners; offline copy said commands "potrebbero essere rifiutati" while backend always refuses them. | One incompatibility banner; offline copy states commands are blocked until the device returns online. |
| 3 | Command form | Visible native checkbox for boolean parameters; HTML native validation could bypass custom Italian errors; server error left the confirmation panel open; field error stayed after editing. | Shared styled `ToggleSwitch` with `Sì`/`No`, `role="switch"`, `aria-required`/`aria-invalid`/`aria-describedby`; `noValidate` form with custom validation; editing clears that field error; confirmation closes on server error; Italian fallback error. |
| 4 | Devices list | Hardware filter initial options hardcoded legacy `esp32`/`rpi_pico`; selecting an unregistered hardware returned 422, and observed legacy devices could produce 422 options. | Options load from the hardware catalog on mount and merge observed device hardware; backend accepts catalog codes or hardware codes present on devices; unknown codes still 422. |
| 5 | Catalog pages | Initial load error rendered the empty state (`Nessun hardware`/`Nessun firmware`) under the error banner. | Error-only view with Riprova; empty state appears only after a successful empty response. |
| 6 | Catalog API/UI | PATCH schemas allowed changing hardware `code` and firmware `version` although the UI stated only the active flag is editable; firmware list sorted versions lexically (`1.10.0` before `1.2.0`). | `code`/`version` are immutable (422 `invalid_request`); API/console copy clarified; firmware list uses natural version order. |
| 7 | Command API/dispatcher | Incompatible auto-disabled devices returned `device_disabled` instead of `device_incompatible` on command creation; a command queued before a catalog change could still be published to an incompatible device. | Compatibility check runs before disabled check; dispatcher verifies compatibility and fails the command with `Device incompatible before dispatch`. |
| 8 | Error presentation | Known backend problem codes surfaced English Problem Details in the Italian console. | `apiErrorMessage` maps known codes to Italian operator messages across all pages and CommandForm; unknown codes fall back to detail; descriptor field types localized. |

## Tests and evidence

- Python: **201 tests** (`tests/test_catalog.py`, `tests/test_commands.py`
  extended for immutable patch, natural version order, observed legacy hardware
  filter, incompatible command refusal and dispatcher incompatibility).
- Frontend: **72 tests in 10 files** (new tests for gated DevicePage command
  panel across incompatible/disabled/offline/available states, boolean switch,
  CommandPage action gating, localized server error closing confirmation,
  HardwarePage error state, catalog-backed/observed hardware filter options).
- `ruff check .`, `ruff format --check .`, `npm run lint`, `npm run typecheck`,
  `npm test -- --run`, `npm run build` and
  `VITE_BASE_PATH=/device-manager/ npm run build` green.
- Live deployment evidence (commit `386a16b`, console bundle
  `index-5q_UK18D.js` / `index-BH6w5gxL.css`, `/health` ok): bundle contains
  `Invio non disponibile`, `command-blocked`, the incompatible/offline gate
  messages and `switch-control`; `POST /devices/{legacy-id}/commands` on the
  incompatible legacy device returns 409 `device_incompatible` (no command
  row); `GET /devices?hardware=esp32` returns 200 total 2 while
  `?hardware=NO_SUCH_BOARD` returns 422 `invalid_query`; PATCH hardware `code`
  and firmware `version` return 422 `invalid_request` and live catalogs remain
  3 hardware / 6 firmware in natural `1.0.0`/`1.1.0` order.
