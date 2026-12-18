# Devices grid UI/UX refinement

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner feedback in the project channel and the
UI/UX review baseline (`ui-ux-review-m1-m2.md`).

## Feedback

- Is the grid presentable? How do I sort the columns?
- "Aggiorna" should carry a standard refresh icon.
- Paginator with two edge buttons ("Precedente"/"Successiva") looks dated.

## Changes

- **Table presentation:** fixed column proportions (device 32%, hardware 16%,
  firmware 15%, state 14%, last contact 23%), 14 px card radius with subtle
  shadow, sticky header, vertically centered cells, monospace UID chip,
  firmware/descriptor hierarchy, status badge with indicator dot, semantic
  `<time>` for last contact. Existing restrained ink/blue/white design tokens
  are preserved.
- **Column sorting:** every column header is a 44 px accessible button with
  sort chevrons and `aria-sort` on the active `<th>`. Backend adds `sort`
  (`name`, `hardware`, `firmware_version`, `status`, `last_seen_at`) and
  `order` (`asc`, `desc`), validated with `422 invalid_query`, applied after
  filters and before pagination. UI defaults to `name` ascending; clicking the
  active column toggles order; date column first opens descending; sort change
  resets offset to 0.
- **Refresh:** "Aggiorna" uses the standard circular refresh SVG icon
  (`aria-hidden`, 18 px), animated while refreshing, disabled during
  load/refresh, respects `prefers-reduced-motion`.
- **Pagination:** hidden when there is only one page (removes the two disabled
  edge buttons seen on the 2-device screenshot). Multi-page view is a compact
  footer bar with range summary left and grouped numbered page buttons plus
  chevron prev/next on the right; current page has `aria-current="page"` and a
  primary fill; long ranges collapse with an ellipsis; all buttons have 44 px
  targets and accessible labels; layout wraps and centers on mobile.

## Verification

- Backend: `test_device_sorting_and_validation` covers all sort keys, natural
  firmware order, null last-seen placement, pagination after sorting and
  invalid sort/order `422 invalid_query`.
- Frontend: `DevicesPage.test.tsx` adds sorting query/`aria-sort`, refresh icon
  presence + paginator hidden for single page, numbered pagination and offset
  navigation.
- Suites: 162 Python tests, 22 frontend tests in 6 files; ruff/eslint clean,
  typecheck and production builds (including `VITE_BASE_PATH`) green.
