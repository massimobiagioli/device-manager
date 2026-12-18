# UI/UX review and rework — M1..M2 console

Date: 2026-12-18
Owner: Rijsbergen (UI/UX Expert)
Scope: React operator console in `frontend/` as delivered in M1..M2 (devices list,
device detail, command detail, command form, shell). Test-lab scope only: no
production or real-device enablement.

## 1. Review summary

The M1..M2 console covers the functional requirements (FR-20..FR-22): it lists
and filters devices, opens device detail with descriptor, messages and command
form, shows command lifecycle and late results, handles loading/empty/error
states and works on a 360 px viewport. The rework below focuses on what blocks
everyday operator work: visual hierarchy, destructive-action safety, scanning
speed, consistent feedback and WCAG AA details.

| # | Finding | Severity | Area | Rework |
|---|---------|----------|------|--------|
| F1 | Primary operator task ("send command") sits below the full descriptor catalog; on a typical device the form is more than a screen below the fold. | High | DevicePage flow | Command card moved above history/messages; descriptor is a closed `<details>` reference at the bottom. |
| F2 | Disable device has no confirmation and no danger styling; one mis-click takes a device offline in the registry. | High | Safety | Inline confirmation panel with danger button, Escape cancel, focus moved to confirm and result banner. |
| F3 | Focus ring `#f0a202` on white is 2.13:1, below WCAG 2.4.11 / 1.4.11 (3:1 non-text contrast). | High | Accessibility | Blue `--focus` (#0b5cad) on light surfaces, amber `--focus-inverse` (#fbbf24) on the ink header. |
| F4 | Firmware filter fires an API request on every keystroke; there is no debounce or pending indicator. | Medium | DevicesPage | 300 ms debounce before the query is sent. |
| F5 | Filtering has no active-filter count, no reset action and the empty state always blames the filters, even on an empty fleet. | Medium | DevicesPage | Active-filter count, "Azzera filtri", separate empty-fleet vs no-match copy. |
| F6 | Manual/background refresh is indistinguishable; refresh disables pagination and shows the same label as initial load, and there is no "last updated" feedback. | Medium | Feedback | `loading` vs `refreshing` states, `aria-busy`, "Aggiornato alle HH:MM", background refresh never disables pagination (disabled only during initial load; request-id guard drops stale responses). |
| F7 | Tables have no captions or scroll-region labels; mobile users get horizontal scroll without an accessible name or keyboard scroll target. | Medium | Accessibility | Captions, `role="region"`, `aria-label` and `tabIndex=0` on every table wrapper. |
| F8 | Device disabled/offline state is only a badge; nothing warns that the command form will fail until the device is enabled/online. | Medium | DevicePage | Warning banner above the command card with distinct disabled/offline copy. |
| F9 | Command lifecycle timeline paints failed/timeout terminal steps with the same success colour as succeeded. | Medium | CommandPage | `timeline-failed` error styling for failed/timeout terminal steps. |
| F10 | Retry/disable confirmations use inconsistent patterns (`window.confirm` on CommandPage, none on DevicePage). | Medium | Consistency | Both use the same inline confirmation panel with heading, Escape cancel and focused confirm action. |
| F11 | Command form: "Prepara comando" is not the primary button, errors are not linked to all controls, and the alertdialog has no heading/focus handling. | Medium | CommandForm | Primary submit, `aria-describedby` on all controls, heading + focus on confirm panel. |
| F12 | Raw protocol values (`channel_data`, `ok`, `rpi_pico`) leak into the UI; enum labels are not localized while the rest of the UI is Italian. | Low | Content | `hardwareLabel`, `messageKindLabel`, `messageOutcomeLabel` maps with raw fallback. |
| F13 | Health pill ignores `worker.alive`: a healthy service with a stale worker still reads "Servizio ok". | Low | Shell | Initial "Verifica servizio..." neutral state, amber "Worker non disponibile" when the worker is stale, red only on failure. |
| F14 | Flat visual system: one card weight for everything, no spacing/radius/shadow tokens, no motion discipline, small nav touch targets. | Low | Visual | Token-driven palette/radius/shadow, sticky ink header with brand mark, nav pill, motion with reduced-motion fallback. |

## 2. Design direction ("wow through restraint")

A calm operations console: deep ink header, cool neutral canvas, white cards
with a single blue action colour and warm amber only for focus/accent. Motion is
limited to 100–180 ms interaction transitions plus a small loading spinner;
all animation and transitions are effectively disabled under
`prefers-reduced-motion: reduce`.

### Tokens

```css
:root {
  --bg: #f3f6fa;
  --surface: #ffffff;
  --surface-soft: #f8fafc;
  --text: #102a43;
  --muted: #526b82;
  --border: #d5dfe9;
  --border-strong: #9fb3c8;
  --primary: #0b5cad;
  --primary-hover: #084b8f;
  --primary-contrast: #ffffff;
  --focus: #0b5cad;          /* on light surfaces */
  --focus-inverse: #fbbf24;  /* on ink header */
  --success: #0f6b3a;
  --success-bg: #e2f6ea;
  --warning: #7a4b00;
  --warning-bg: #fff6db;
  --error: #9b1c1c;
  --error-bg: #fdecec;
  --neutral-bg: #e8edf2;
  --radius: 12px;
  --shadow-sm: 0 1px 2px rgba(16, 42, 67, 0.06);
  --shadow-md: 0 10px 28px rgba(16, 42, 67, 0.08);
}
```

Contrast checks (WCAG): primary on white 6.67:1; ink on white 13.8:1; muted
#526b82 on white 5.5:1 and on canvas ~5.1:1; focus blue 6.67:1 on white
and ~6.1:1 on canvas; focus amber 9.22:1 on the ink header and 7.76:1 on the header gradient end; badge pairs >= 5.6:1.

### Layout and hierarchy

- **Shell**: sticky ink header with brand mark, single nav pill, health pill
  showing a status dot and text. Add "Vai al contenuto" skip link retained.
  Mobile: brand and health on the first row, nav below; all tap targets >= 44 px.
- **DevicesPage**: page header with live result count and "Aggiornato alle HH:MM";
  filter card with active-filter summary + "Azzera filtri"; result toolbar with
  refresh state (`aria-busy`, "Aggiornamento…"); semantic table with caption and
  accessible horizontal scroll region; distinct empty states (empty fleet vs
  filtered empty); pagination in a `<nav>` with live range text.
- **DevicePage**: order by operator intent:
  1. identity + status badges + primary actions (enable/disable with inline
     confirmation, refresh)
  2. compact status summary card
  3. disabled/offline guidance banner when relevant
  4. "Invia comando" card (top of main content)
  5. "Cronologia comandi" card
  6. "Messaggi recenti" card with channel filter
  7. "Descriptor attivo" as collapsible reference (`<details>`), closed by
     default, with version and channel/command counts in the summary; the
     expanded body shows hash and heartbeat.
- **CommandForm**: primary "Prepara comando" button, parameter labels derived
  from the descriptor, required marker and legend, `aria-describedby` on every
  control, inline confirmation panel with heading and focus moved to the confirm
  button, success state with link to the new command.
- **CommandPage**: status badge + colour-coded timeline (success green, failure
  red, pending neutral), details grid, inline retry confirmation replacing
  `window.confirm`; "Invia nuovo comando" is the primary link and "Riprova
  comando" is a secondary button offered for failed/timeout commands.
- **Feedback**: every async action ends with `role="status"` success text or
  `role="alert"` error; background polls never blank the page or steal focus.

## 3. Accessibility checklist (verified against rework)

- Semantic landmarks: `header`, `nav`, `main`, `footer`, section headings.
- Keyboard: skip link, visible 3 px focus ring with 2 px offset, scrollable
  table regions focusable, no keyboard traps.
- Contrast: normal text >= 4.5:1, UI control/focus indicators >= 3:1.
- Forms: every input/select/checkbox has a visible label; errors use
  `aria-invalid` + `aria-describedby`; required fields marked in text.
- Tables: `<caption>` and `scope="col"`; scroll containers labelled.
- Dynamic state: `role="status"` / `aria-live="polite"` for refresh and success,
  `role="alert"` for errors; polling pauses on hidden tabs.
- Motion respects `prefers-reduced-motion`.
- Responsive rules cover 360 px and tablet/desktop widths: single-column
  mobile header/filters, scrollable table regions and `overflow-x: hidden` on
  the page. Smoke checked at 360 × 800, 768 × 1024 and 1440 × 900 viewports
  with no horizontal page overflow; 360 uses the mobile header/filter stack.

## 4. Verification

- `npm run lint`, `npm run typecheck`, `npm test`, `npm run build` (and build with
  `VITE_BASE_PATH=/device-manager/`).
- No secrets or fixed IPs in bundle; same-origin relative API paths unchanged.
- No backend contract changes; UI keeps `/api/v1` shapes and CSRF header.

## 5. Validation (2026-12-18)

### UI/UX validation (Rijsbergen)

Re-checked every row of the review table against the reworked code, tests and
CSS. Issues found during validation and fixed in the same rework pass:

- **F11 legend**: required-field asterisk existed without an explanatory hint;
  added "I campi contrassegnati con asterisco (*) sono obbligatori." above the
  form grid when the command declares required params.
- **F10/CommandPage CTA hierarchy**: validated against the final tests and
  implementation: "Invia nuovo comando" stays the primary link; "Riprova
  comando" is a secondary button shown for failed/timeout with inline
  confirmation. Review text aligned with this hierarchy.
- **F14/Shell touch targets**: the header nav link could be under 44 px tall;
  set to 44 px inline-flex, and breadcrumb links kept at least 24 px high.
- **F1/Anchor offset**: sticky header could cover the `#command-heading` anchor
  used by "Vai a Invia comando"; added `scroll-padding-top: 5.5rem`.
- **Doc alignment**: corrected motion wording (no entrance animations),
  descriptor summary content (version/counts in summary, hash/heartbeat in
  body), CommandPage CTA wording and the viewport verification claim.

Validation checks:

- Contrast: primary `#0b5cad` on white 6.67:1 (6.15:1 on canvas); ink 14.64:1;
  muted `#526b82` 5.55:1 on white (5.12:1 on canvas); focus amber 9.22:1 on
  `#0b2545` and 7.76:1 on `#13315c`; danger `#b42318` with white 6.57:1.
- Source scan: no fixed private IPs, passwords, secrets or private keys in
  `frontend/src`.
- All interactive controls have visible labels/focus styling; tables have
  captions, `scope="col"`, accessible scroll regions and `tabIndex=0`; polling
  is paused while the tab is hidden; `prefers-reduced-motion` is present.
- Frontend checks: lint, typecheck, 19 tests in 6 files and production build
  (including `VITE_BASE_PATH=/device-manager/`) pass.
- Local browser smoke with mocked same-origin API at 360 × 800, 768 × 1024 and
  1440 × 900 viewports: no horizontal overflow on list, detail or command page;
  header nav is 44 px high; device list/detail content order is Stato, Invia
  comando, Cronologia, Messaggi, Descriptor; required-fields hint appears once;
  failed command timeline is red; disabled device warning is present; inline
  disable confirmation and command confirmation move focus to the confirm
  button and support Escape cancel.
- Limits: no backend, API contract, infra, deploy or Gate P change. Live check
  behind Kong and a full screen-reader pass remain to be run before release.

### Peer validation (Rep, 2026-12-18)

Validated the review against the working-tree frontend, the backend API contract,
WCAG contrast calculations and automated tests. Test-lab scope and no
backend/infra/Gate P changes remain unchanged.

- **Confirmed:** F1-F5 and F7-F14 match the implementation and tests; F6
  behaviour is correct with the wording correction below. Contrast values were
  recalculated: primary on white 6.67:1, old focus ring 2.13:1, new focus ring
  6.15:1 on canvas, header focus 9.22:1 / 7.76:1 on the header gradient, muted
  text 5.55:1 on white and 5.12:1 on canvas.
- **Corrections applied during validation:**
  - F6 wording corrected: background refresh does not disable pagination;
    pagination is disabled only during initial load, and a request-id guard
    discards stale responses.
  - DevicePage outcome filter: removed the "Duplicato" option because
    `GET /api/v1/devices/{id}/messages` accepts only `ok` and `rejected`
    (other values return 422); duplicate rows are still labelled "Duplicato"
    in the table badge.
  - CommandForm: added the required-fields legend (`*`), `aria-required` and
    screen-reader required text on every required control; boolean checkboxes
    do not use HTML `required` so `false` remains a valid value.
  - CommandPage hierarchy aligned with the review: "Invia nuovo comando" is the
    primary link, "Riprova comando" is the secondary button.
  - Touch targets: nav links and text-link buttons have minimum height 44 px;
    checkboxes are 24 px per WCAG 2.5.8.
- **Verification:** `npm run lint`, `npm run typecheck`, `npm test` (6 files,
  19 tests, including new health neutral/healthy/worker-stale/failure tests,
  firmware-filter debounce, outcome-filter API contract, required legend/ARIA
  and primary/secondary hierarchy assertions) and `npm run build` green.
  Backend suite remains 161 Python tests green. Live Kong/deploy verification
  was not repeated here.
