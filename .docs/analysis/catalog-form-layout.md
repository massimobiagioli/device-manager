# Catalog form layout and active toggle switch

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner feedback on the Nuovo firmware form
screenshot: awkward field alignment and an ugly native Attivo checkbox.

## Problem

The Nuovo hardware / Nuovo firmware forms reused `.filters-grid`
(`auto-fit minmax(160px, 1fr)`), which gave the native 24px checkbox a full
equal-width grid column. The native blue checkbox sat at the top of that column
with no control box, so labels, inputs and the checkbox did not align visually.

## Changes

- Replaced the generic filter grid in both catalog forms with dedicated,
  aligned grids in `frontend/src/styles.css`:
  - `.catalog-form-grid` with `align-items: end` and `gap: 0.85rem`;
  - `.catalog-form-grid-firmware`: Hardware / Versione / Descrizione / Stato
    proportions `0.9fr / 0.7fr / 1.55fr / 0.95fr`;
  - `.catalog-form-grid-hardware`: Codice / Descrizione / Stato proportions
    `0.95fr / 1.85fr / 0.95fr`;
  - all inputs/selects fill their field width; at `820px` the grids wrap to two
    columns, at `560px` to one column.
- Added `frontend/src/components/ToggleSwitch.tsx`: an accessible
  `input[type=checkbox][role=switch]` wrapped in a 44px bordered control that
  matches the height, radius and border of the text/select inputs. It shows a
  green active track with moving thumb and the status text
  `Attivo` / `Disattivato`; the field label above is `Stato`.
  - `aria-label="Attivo"` keeps the accessible name stable while the checked
    state carries the on/off value; focus-within and `:focus-visible` rings are
    visible, and the hit area is the full 44px control.
- Hardware and firmware forms now share this exact layout and switch; the
  submitted payload keeps `active: true/false` unchanged.

## Tests

- Added `HardwarePage` and `FirmwarePage` tests for the aligned catalog grid,
  the shared `role="switch"` named `Attivo`, the visible `Disattivato` state
  text after clicking, posting `active: false`, and the form resetting to
  `Attivo` after creation.
- Frontend suite: **36 tests in 8 files**; lint/typecheck/build including
  `VITE_BASE_PATH=/device-manager/` green. Python unchanged (**175** tests,
  ruff clean).

## Live verification (2026-12-18)

- Deployed `909bdf2`; console `https://magicbox.local/device-manager/` returns
  `200`; bundle `index-B1F7CKGV.js` / `index-z3aeRmeF.css`.
- Live JS bundle contains the shared switch and form grid classes
  (`switch-control`, `switch-track`, `switch-thumb`,
  `catalog-form-grid-hardware`, `catalog-form-grid-firmware`).
- Live CSS includes the aligned grids (`minmax(0,1.55fr)`), switch styles and
  responsive breakpoints at `820px`/`560px` (compiled `width<=820px` /
  `width<=560px`).
- Live APIs remain healthy: 3 hardware rows, 6 firmware rows; `/health` `ok`.
- Automated tests: **36 frontend tests in 8 files** including aligned-form and
  switch tests on both Hardware and Firmware; Python unchanged **175**.
