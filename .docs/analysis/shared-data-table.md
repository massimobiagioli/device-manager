# Shared sortable table widget and block paginator

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner feedback that hardware and firmware
tables must match the devices table, use the same widget, be sortable on every
column and have the block paginator.

## Shared widget

`frontend/src/components/DataTable.tsx` now renders the table grid and block
paginator for all three console tables:

- `/devices` — Dispositivi
- `/hardware` — Catalogo hardware
- `/firmware` — Catalogo firmware

It uses the same `.devices-table` / `.table-wrap` styling, accessible region
label, screen-reader caption, sticky header, fixed column layout via
`<colgroup>` widths, 44px sortable header buttons with `SortIcon`,
`aria-sort` (`ascending`/`descending`/`none`) and row hover accent.

Every column is sortable:

- **Dispositivi**: Dispositivo, Hardware, Firmware, Stato, Ultimo contatto
  (server-side `sort`/`order`, validated by the API; same as before).
- **Hardware**: Codice, Descrizione, Attivo.
- **Firmware**: Hardware, Versione, Descrizione, Attivo.

Hardware and firmware sort locally over the loaded catalog list using the
shared `sortTableRows` helper in `frontend/src/lib/table.ts` (stable sort,
natural numeric string comparison so `1.10.0` sorts after `1.9.0`, booleans
false before true ascending). Sorting resets to page 1.

## Block paginator

`frontend/src/lib/table.ts` holds `paginationSequence` (pages 1–7 directly,
otherwise first/last plus current neighbors with ellipsis blocks). The same
`DataTable` paginator renders on every table whenever rows exist, including
single-page tables:

- summary `Mostrando <start>–<end> di <total>`;
- previous/next 44px arrow buttons disabled at the edges;
- numbered page buttons with `aria-current="page"`; compact ellipsis blocks;
- page size 10 for all tables;
- devices paginator still calls the API by `offset`; hardware/firmware paginate
  the sorted client-side list.

Devices, hardware and firmware all show the paginator even with one page, so
the grid and controls are visually and behaviorally identical.

## Tests

- `DevicesPage.test.tsx`: block paginator visible on one page with page 1
  current and disabled arrows; existing server-side sorting and multi-page
  offset navigation assertions remain green.
- `HardwarePage.test.tsx`: every column sortable, `aria-sort`, descending code
  order, page 2 block navigation and reset to page 1 on sort; shared paginator
  visible on the one-row test.
- `FirmwarePage.test.tsx`: every column sortable, natural version order
  (`1.11.0` before `1.9.0` in descending test data), page 2 navigation; shared
  paginator visible on the one-row test.
- Frontend suite: **34 tests in 8 files**; lint/typecheck/build including
  `VITE_BASE_PATH=/device-manager/` green. Python suite unchanged (**175**
  tests, ruff clean).

## Live verification (2026-12-18)

- Deployed `7b7507b`; console `https://magicbox.local/device-manager/` returns
  `200`; bundle `index-Bn3GotJP.js` / `index-Dkzg_7iB.css`.
- Live JS bundle contains the shared paginator labels for all three tables
  (`Paginazione dispositivi`, `Paginazione hardware`, `Paginazione firmware`);
  shared sort buttons are rendered from the column definitions
  (`Ordina per <label>`), covering every column of all three tables.
- Live CSS still carries `.devices-table` and `.pagination`, and fixed
  `nth-child` width rules are gone (column widths now come from the shared
  `<colgroup>`).
- Live APIs remain populated: 3 hardware rows, 6 firmware rows (`1.0.0` and
  `1.1.0` per hardware); `/health` is `ok`.
- Automated test evidence: **34 frontend tests in 8 files** cover the shared
  widget, per-column sorting, `aria-sort`, page 2 block navigation and
  single-page paginator on devices.
