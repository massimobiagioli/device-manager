# Responsive left side menu

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner request for a nice responsive left side
menu with all navigation items.

## Layout and behaviour

- Desktop (`> 900px`): dark MagicBox navy **left sidebar** (`252px` wide,
  sticky full height, scrollable) with brand, grouped navigation
  (**Operatività → Dispositivi**, **Catalogo → Hardware, Firmware**) and a
  bottom status area containing the health badge. Main content and footer sit
  to the right in a flexible column with a wider content area (`1240px`).
- Mobile/tablet (`<= 900px`): compact sticky top bar with a 44px **Apri
  menu** button and the Device Manager brand. The sidebar becomes an
  off-canvas drawer (`min(84vw, 286px)`) with a dimmed backdrop; it is hidden
  with `visibility` when closed so links stay out of the tab order.
- Navigation uses `NavLink` with active styling (amber left accent and icon
  highlight), so `/devices`, `/devices/:id`, `/hardware` and `/firmware` keep
  their active item. The drawer closes on link click, route change, backdrop
  click and `Escape`.
- Accessibility: skip link remains first, `<aside>` has
  `aria-label="Navigazione laterale"`, `<nav>` has
  `aria-label="Navigazione principale"`, section labels are associated via
  `aria-describedby`, toggle exposes `aria-controls`, `aria-expanded` and a
  changing accessible name, focus outlines and reduced-motion rules remain in
  place.

## Files and tests

- `frontend/src/App.tsx` — shell structure, drawer state, Escape/route close.
- `frontend/src/components/Icons.tsx` — Devices, Hardware, Firmware, Menu,
  Close icons.
- `frontend/src/styles.css` — sidebar, mobile top bar, backdrop, responsive
  breakpoint and focus/transition styling.
- `frontend/src/App.test.tsx` — verifies left sidebar landmark, grouped links,
  active state, drawer toggle/`aria-expanded`, Escape close and close on
  navigation.
- Frontend suite: **32 tests in 8 files**, lint/typecheck/build including
  `VITE_BASE_PATH=/device-manager/` green.

## Live verification (2026-12-18, build #40)

- Deployed commit `f43ee43` (includes `0ead461` sidebar and fixtures plus
  Neeskens dashboard-test fix); console `HEAD https://magicbox.local/device-manager/`
  returns `200`.
- Live bundle `index-DfQn0wuY.js` contains `Apri menu`, `Chiudi menu`,
  `Navigazione laterale`, `Operatività`, `Catalogo`, `Dispositivi`, `Hardware`,
  `Firmware`, `nav-section-label` and `sidebar-backdrop`.
- Live CSS `index-U45dhOFG.css` contains `.app-sidebar` (`width: 252px`,
  sticky), `.mobile-topbar`, `.menu-toggle`, `.sidebar-backdrop`,
  `.nav-section-label`, the minified breakpoint `@media (width<=900px)` and the
  off-canvas transform `translate(-105%)` / open `translate(0)`.
