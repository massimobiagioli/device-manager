# Menu a tendina per le azioni (2026-12-19)

Feedback owner seq5882 (screenshot elenco Firmware): i pulsanti Modifica /
Scarica Boilerplate / Elimina nella colonna Azioni erano impilati e poco
usabili. Richiesta: gestire le azioni con una dropdown ovunque.

## Componente riutilizzabile

`frontend/src/components/ActionMenu.tsx`:
- pulsante trigger secondario `Azioni` con icona chevron (`ChevronDownIcon` in
  `Icons.tsx`), `aria-haspopup="menu"`, `aria-expanded`, `aria-controls`,
  `aria-label` specifico per riga/dispositivo;
- menu renderizzato con portal in `document.body`, `position: fixed` calcolato
  dal trigger (`right`/`left`, apertura sopra se manca spazio sotto), così non
  viene tagliato dal contenitore scrollabile/sticky delle tabelle; chiusura su
  click esterno, resize, `Esc` e cambio pagina/filtro (smontaggio);
- voci `role="menuitem"` (button o Link per navigazione SPA), icona, etichetta,
  stato `disabled`/`aria-disabled`, stile pericoloso rosso per Elimina,
  separatore prima dei gruppi distruttivi; un solo menu aperto alla volta
  (l'apertura di un altro chiude il precedente);
- tastiera: click/Enter/Space/ArrowDown/ArrowUp aprono il menu e portano il
  focus alla prima/ultima voce abilitata; ArrowDown/ArrowUp/Home/End navigano
  saltando le voci disabilitate; Enter/Space attivano; `Esc` chiude e restituisce
  il focus al trigger (listener capture con `stopPropagation`, così non annulla
  una modifica in corso o altre azioni globali); Tab chiude; focus visibile;
  target 40 px desktop / 44 px mobile; `prefers-reduced-motion` rispetta la
  rotazione del chevron;
- il focus torna al trigger della riga dopo Annulla/e fine modifica o chiusura
  della conferma di eliminazione (`data-hardware-actions`/`data-firmware-actions`).

## Dove è applicato

- **Hardware** (`HardwarePage`): colonna Azioni con un solo pulsante `Azioni`
  (`aria-label="Azioni hardware <CODICE>"`); menu con `Modifica`, separatore,
  `Elimina`. Voci disabilitate durante modifica/salvataggio come i vecchi
  pulsanti. Colonna ridotta al 18%, Descrizione 40%, Attivo 20%.
- **Firmware** (`FirmwarePage`): colonna Azioni con `Azioni firmware <CODICE>
  <VERSIONE> per <HARDWARE>`; menu con `Modifica`, `Scarica Boilerplate`
  (mostra `Preparazione…` e `aria-busy` durante il download), separatore,
  `Elimina`. Colonna 16%, Descrizione 30%, Attivo 18%, Codice 12%, Hardware 14%,
  Versione 10%. Nessun pulsante azione visibile nella riga finché il menu non è
  aperto.
- **Dettaglio dispositivo** (`DevicePage`): badge Tipo/Stato restano visibili;
  le azioni sono nel menu `Azioni dispositivo <NOME>`: `Apri nel simulatore`
  (solo virtuali, Link), `Abilita`/`Disabilita` (stessa conferma inline e
  blocco dispositivo incompatibile), separatore, `Aggiorna`.
- **Simulatore · virtual device** (`SimulatorPage`): menu `Azioni dispositivo
  virtuale` con `Apri in Dispositivi` (Link), `Sgancia dal progetto` (disabilitato
  durante RUN/pausa e busy), separatore, `Invia heartbeat` (disabilitato se non
  in RUN, stesso tooltip). I controlli della testata simulatore restano
  visibili: `Carica esempio`, `Compila`, `Playbook`, `Esporta progetto`,
  `Importa progetto`, `Flash` secondario.

## Verifica

- Nuovo `ActionMenu.test.tsx`: attributi ARIA, apertura/chiusura, focus iniziale,
  ArrowDown/Up, Skip voci disabilitate, Enter, ArrowUp dal trigger (ultima voce),
  Esc con ritorno focus, click esterno, un solo menu aperto tra due istanze,
  separatore e pericolosità.
- Aggiornati i test HardwarePage/FirmwarePage/DevicePage/SimulatorPage: menu
  chiuso di default senza pulsanti azione sparsi, apertura dropdown, voci
  Modifica/Scarica Boilerplate/Elimina, disabilitazioni durante modifica,
  conferme/409 invariati, link e azioni dispositivo tramite menuitem.
- Suite **163 frontend in 16 file** e **229 Python** verdi; Ruff, ESLint,
  typecheck, build e `VITE_BASE_PATH=/device-manager/` puliti. Verifica visiva
  locale del menu Firmware in pagina (1265×715) con trigger compatto e popover
  bianco allineato a destra, senza clipping.

## Verifica live (commit `e5b676f`)

Bundle live `index-B0PLUeGr.js` (549.217 byte), CSS `index-BgDUVbqn.css`
(75.577 byte), `/health` 200. Stringhe presenti nel bundle live: `Azioni
hardware`, `Azioni firmware`, `Azioni dispositivo`, `aria-haspopup`,
`action-menu-popover`, `action-menu-item`, `Scarica Boilerplate`, tooltip
`Flash virtuale: installa il firmware sul dispositivo virtuale`. CSS live
contiene `.action-menu-popover`, `.action-menu-trigger`,
`.action-menu-item.is-danger` e `position:fixed` per il portal. Anteprima
visiva locale del menu Firmware verificata a 1265×715: colonna Azioni con un
solo pulsante `Azioni`, popover bianco allineato a destra senza clipping.

## Update 2026-12-20: gear trigger in table rows

Owner feedback (seq6122, Hardware screenshot): the "Azioni" column header and
the "Azioni" button in every row are redundant and the layout looks poor.

- `ActionMenu` gets `variant: 'labeled' | 'icon'` (default `labeled`). `icon`
  renders a 40×40 px (44×44 px under 760 px) square trigger with only a gear
  (`GearIcon` in `Icons.tsx`), `title="Azioni"`, no chevron; the row-specific
  `aria-label` is unchanged, so screen readers and tests still get
  "Azioni hardware <CODE>" / "Azioni firmware <CODE> <VERSION> per <HW>".
  The gear turns 45° on hover/open (disabled with `prefers-reduced-motion`).
- Hardware and Firmware rows use `variant="icon"`; the column is centred and
  narrowed (Hardware 10%, Firmware 8%); Description gets the space back
  (48% / 38%). `.firmware-catalog-table` min-width drops from 1120 px to 940 px,
  so the Firmware table no longer scrolls horizontally at a 1265 px viewport
  (before, the Attivo column slid under the sticky actions column).
- Device detail and simulator virtual-device menus keep the labelled
  `Azioni ▾` trigger: they are page/panel actions with no column header.
- Fix: the fixed-position popover now follows its trigger on any scroll
  (window or scrollable container, capture listener); before, scrolling with a
  menu open left it detached from the row.
- Verified locally in a real browser at 1265×715 against a local backend:
  gear 40×40 centred in the cell, Firmware table width 955/955 (no scroll),
  menu items Modifica / Scarica Boilerplate / Elimina, menu 4 px below the
  trigger before and after a 75 px page scroll. Mobile not checked in a
  browser.
