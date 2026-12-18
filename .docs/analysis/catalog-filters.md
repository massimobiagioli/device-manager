# Hardware and firmware catalog filters

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner feedback that Hardware and Firmware
views had no filters (unlike Devices).

## Filters added

Both catalog views now show a `.filters` panel with the same toolbar, count,
`Azzera filtri` action, field styles and responsive grid used by Devices.

### Hardware (`/hardware`)

- **Stato**: `Tutti`, `Attivo`, `Disattivato` (matches `item.active`).
- **Cerca**: case-insensitive text search over `code` and `description`
  (`type="search"`, placeholder `Codice o descrizione`).
- Filter form `aria-label="Filtri hardware"`.
- Toolbar shows `3 hardware` or `1 di 3 hardware · 1 filtro attivo` while
  loading `Caricamento hardware...`.
- Filtered result feeds client-side sorting and the shared block paginator;
  changing a filter resets to page 1.

### Firmware (`/firmware`)

- **Stato**: `Tutti`, `Attivo`, `Disattivato` (matches `item.active`).
- **Hardware**: `Tutti` or one of the loaded hardware catalog rows, matched by
  `hardware_id` and labelled with `code`.
- **Cerca**: case-insensitive text search over `hardware_code`, `version` and
  `description` (`type="search"`, placeholder `Versione, descrizione o hardware`).
- Filter form `aria-label="Filtri firmware"`.
- Toolbar shows `6 firmware` or `2 di 6 firmware · 1 filtro attivo` while
  loading `Caricamento firmware...`.
- Filtered result feeds client-side sorting and the shared block paginator;
  changing a filter resets to page 1.

Both pages keep the existing creation forms and table toggles. When filters
match no rows the page shows a dedicated empty state (`Nessun hardware trovato`
/ `Nessun firmware trovato`, message and `Azzera filtri` button) instead of an
empty table. `Azzera filtri` appears both in the toolbar and in the filtered
empty state, clearing all filters and returning to page 1. If the catalog
itself is empty, the original first-item empty state (`Nessun hardware` /
`Nessun firmware`) remains.

Filtering is client-side over the already loaded catalog list, consistent with
the existing client-side sorting and pagination; no backend change was needed
(the catalog APIs already return the full lists).

## Tests

- Added `HardwarePage filters` and `FirmwarePage filters` tests covering
  search by code/description, status active/inactive, firmware hardware select,
  version search, filtered counts with active filter count, filtered empty
  state, and reset from the toolbar (`Azzera filtri`).
- Updated existing form tests to scope `Stato`/`Hardware` queries to their
  forms now that the filter panel has labels with the same visible names.
- Frontend suite: **38 tests in 8 files**; lint/typecheck/build including
  `VITE_BASE_PATH=/device-manager/` green. Python unchanged (**175** tests,
  ruff clean).

## Live verification (2026-12-18)

- Deployed `0649c3f`; console `https://magicbox.local/device-manager/` returns
  `200`; bundle `index-kDi8e2-C.js` / `index-z3aeRmeF.css`.
- Live JS bundle contains `Filtri hardware`, `Filtri firmware`,
  `Filtri dispositivi`, `Nessun hardware trovato`, `Nessun firmware trovato`,
  the search placeholders `Codice o descrizione` /
  `Versione, descrizione o hardware` and `Azzera filtri`.
- Live APIs remain healthy: 3 hardware rows, 6 firmware rows; `/health` `ok`.
- Automated tests: **38 frontend tests in 8 files** including new filter tests
  for both catalog pages; Python unchanged **175**.
