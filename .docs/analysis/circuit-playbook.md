# Circuit Playbook: dynamic kit, LEGO-style instructions, HTML/PDF and MagicBox storage

Date: 2026-12-18
Owner: Rep (Lead Dev), implementing the owner request (`Nel simulatore devi
anche generare dinamicamente la distinta dei componenti (kit), le istruzioni
di montaggio ... tipo libretto di istruzioni delle lego. Devo anche poter
aprire su un altro tab del browser o scaricare il Playbook ... facilmente
comprensibile anche da un ragazzo di 10 anni`) and the follow-up requirement
that the Playbook is saved in MagicBox storage.

## Operator experience

- The simulator top bar has **Playbook** next to **Compila** / **Flash**.
- Clicking it opens the **Playbook del circuito** dialog:
  - the backend validates the current project (active catalog
    hardware/firmware, matching board, wires/pins, firmware pins and static
    `ROBOTFILE_YAML`), generates a deterministic revision and saves it before
    showing any action;
  - the panel shows project/hardware/firmware/kit/steps summary, the grouped
    dynamic kit (`Scheda e basetta`, `Componenti`, `Fili jumper`, plus
    `Pezzi extra nel banco`), warnings for unconnected widgets, the saved
    revision number and a note that the Playbook updates on the next circuit
    change;
  - **Apri in nuova scheda** is a real `target="_blank"
    rel="noopener noreferrer"` link to the stored standalone HTML view;
  - **Scarica PDF** is a real download link to the stored PDF with filename
    `playbook-<slug>-r<revision>.pdf`;
  - loading (`Preparo il Playbook...`), empty circuit helper, Italian errors
    with **Riprova** and disabled actions while loading are explicit; the
    dialog closes with Chiudi, Esc or backdrop click.
- Legacy/non-compatible projects are rejected server-side with Italian
  messages and create no Playbook snapshot.

## Dynamic kit generation

`app/simulator/playbook.py` is deterministic and derives everything from the
validated project:

- board: `Scheda <hardware label>` with control-board detail;
- breadboard: dimensions default `10 × 30` (or `rows`/`columns` properties when
  present) and derived points `rows*columns + 100` → `400 punti (fori +
  binari)`;
- LEDs grouped by colour (`LED rosso ×2`), resistor grouped by canonical value
  (`Resistore 220 Ω`, kΩ/MΩ), pushbuttons by contact (`Pulsante momentaneo
  (NA)` / `Pulsante normalmente chiuso (NC)`), power supplies by voltage;
- wires aggregated as `Fili jumper ×N` with colour breakdown and estimated
  length range (`circa X–Y cm`);
- unconnected non-support widgets remain in the kit under `Pezzi extra nel
  banco` marked `extra non collegato`, with an Italian warning; they have no
  assembly step;
- total `kit_count` includes all pieces and wires; USB cable and computer are
  listed under "Serve anche a casa" and are not counted.

## LEGO-style instructions

`build_steps` generates a deterministic action order with one page per step:

1. **Prepara il banco di lavoro**: board and breadboard placement with a
   friendly analogy for the breadboard ravine;
2. one placement step per connected LED / resistor / pushbutton / power widget
   with exact wire-derived coordinates, child-friendly imperative Italian,
   polarity/resistor/button tips and emphasis on the new part;
3. one wire step per wire, coloured and with exact endpoint labels (`pin D1
   della scheda …`, `gamba lunga (+)`, `foro A1 della breadboard`, …);
4. **Controlla tutto il montaggio**: concrete checks derived from the actual
   circuit (board/firmware, LED polarity, resistor value, wire count, no LED
   without resistor).

Each step carries `parts`, `instruction`, `coords`, `tip`, `visual` (visible
and new components/wires) and `checks`; difficulty (Facile/Medio/Avanzato) and
estimated time are derived from kit and step counts. Copy uses short Italian
sentences, explains technical words with analogies, states safety rules (no
soldering, USB disconnected while wiring, adult for first power-on, no mains
voltage, small parts away from mouth) and is honest that the LED lights only
on the virtual workbench.

## Standalone HTML and PDF

- HTML (`render_playbook_html`): self-contained document with inline CSS and
  inline SVG only, no external URLs and no scripts. Pages: cover with safety
  box and hero circuit, kit page with checkboxes/progress/total and home
  supplies, annotated breadboard guide, one illustrated step per page with
  parts ribbon/new part highlight/instruction/coordinates/tip/step checkbox and
  progress dots, final "Accendi e gioca" page with four onboarding actions,
  troubleshooting table, learned skills and "Per i grandi" provenance note.
  All dynamic text is HTML-escaped. Print CSS uses A4 portrait pages with page
  breaks; responsive layout handles mobile without horizontal scroll.
- PDF (`app/simulator/playbook_pdf.py`): dependency-free pure-Python generator
  producing an A4 PDF from the same manifest and circuit, using built-in PDF
  Type1 fonts and vector drawing for cover, kit, breadboard guide, illustrated
  steps and final page. No system browser/WeasyPrint install is needed; PDF
  metadata includes title/author Device Manager. Checksum and size are
  recorded in the manifest.

## Storage and API

- **MagicBox storage (RustFS, ADR-0018)**: production uses
  `PLAYBOOK_STORAGE_BACKEND=s3` with endpoint `https://magicbox.local:9100`
  (HTTPS, path-style, region `us-east-1`, MagicBox CA at
  `/run/magicbox-ca.crt`), bucket `device-manager-playbooks` (default) and
  prefix `device-manager/playbooks`. Scoped credentials
  `PLAYBOOK_S3_ACCESS_KEY` / `PLAYBOOK_S3_SECRET_KEY` come only from the
  Portainer stack environment (never repo/config/logs). Each snapshot writes
  four objects `s3://<bucket>/<prefix>/<project_key>/<revision:04d>-<hash[:12]>/`:
  `manifest.json`, `kit.json`, `playbook.html`, `playbook.pdf`; manifest is
  uploaded last. If the bucket is missing and
  `PLAYBOOK_S3_AUTO_CREATE_BUCKET=true`, the app calls `CreateBucket`
  (idempotent; pre-creating the bucket and using scoped credentials without
  CreateBucket also works). Partial upload failures delete already-written
  objects and return 503 `playbook_storage_unavailable`. The manifest and API
  response carry `storage: {backend: "s3", path: "s3://..."}` and the DB
  `storage_path` column stores the same location.
- Local filesystem backend (`PLAYBOOK_STORAGE_BACKEND=local`, default for
  development/tests) writes atomic snapshot directories under
  `PLAYBOOK_STORAGE_DIR` (default `storage/playbooks`), same four files.
- Durable database mirror: migration `0009_simulator_playbooks` adds
  `simulator_playbooks` (project key, optional simulator device, revision,
  content hash, manifest JSON, HTML text/checksum, PDF bytes/checksum, size,
  storage path, timestamp). HTML/PDF endpoints are served from the stored row so
  they remain available across container redeploys even if host storage is
  remounted; snapshots are retained per project for the latest
  `PLAYBOOK_RETENTION_REVISIONS` (default 5) and older DB rows/files are
  cleaned automatically; retention deletion also removes the S3 objects
  (`DeleteObject` for the four keys) or local snapshot directory.
- Idempotency: `content_hash` covers project name/hardware/firmware/language,
  firmware code, extracted static RobotFile hash, components and wires. If it
  equals the latest snapshot for the same project/device key, POST returns
  `200` with the existing revision; otherwise a new revision is created
  (`201`). Code or descriptor changes produce a new revision.
- Endpoints (same session CSRF/Origin/body-limit middleware as the console;
  POST body limit allows the bounded project snapshot):
  - `POST /api/v1/simulator/playbook` — body `{name, hardware,
    firmware_version, language, code, components, wires,
    simulator_device_id?}`; validates through the same simulator compatibility
    rules (static `ROBOTFILE_YAML`, active catalog hardware/firmware, board,
    wires/pins, firmware pins/descriptor coherence). Returns manifest, dynamic
    `kit`, `steps`, counts, warnings and HTML/PDF URLs; 422
    `playbook_invalid_project` with Italian detail/errors, 404
    `playbook_device_not_found`, 503 `playbook_storage_unavailable` if storage
    configuration/write fails (missing S3 credentials, non-HTTPS endpoint,
    network/S3 error).
  - `GET /api/v1/simulator/playbook/{id}` — stored manifest JSON.
  - `GET /api/v1/simulator/playbook/{id}/view` — inline HTML with
    `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline';
    img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
    `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.
  - `GET /api/v1/simulator/playbook/{id}/pdf` — `application/pdf` attachment
    with `playbook-<slug>-r<revision>.pdf`.

## Verification

- Backend `tests/test_playbook.py` (4 tests): dynamic kit aggregation and
  extra-widget warning; deterministic steps; standalone HTML escaping and no
  scripts/external URLs; PDF parsed by `pypdf` with expected page count and
  extracted Italian text; storage files manifest/kit/HTML/PDF; manifest/view/PDF
  endpoints and headers; idempotent reuse; LED colour change new revision/HTML;
  invalid board/RobotFile/language/shape/hardware rejections create nothing;
  storage failure 503; retention keeps latest 2 revisions/removes old files;
  missing Playbook 404. `tests/test_migrations.py` verifies the new table and
  columns. Total **211 Python tests**; ruff check/format green.
- Frontend `SimulatorPage.test.tsx` adds Playbook panel generation/kit/
  warnings/links/download/close and Italian error/Riprova tests; total
  **74 frontend tests in 10 files**; ESLint, typecheck, build and
  `VITE_BASE_PATH=/device-manager/` build green.
- Live verification (commit `edc349f`, bundle `index-Cj8LIDWo.js` /
  `index-BN7aoizh.css`): live POST for ESP8266 1.0.0 project generated
  revision 1 (11 pieces, 11 steps) saved in storage; second POST reused it
  (`200`, same playbook_id, `created: false`); stored HTML view returns 73 KB
  with kit/step/final content, no scripts/external URLs, CSP inline-style +
  nosniff headers; stored PDF returns 83 KB valid PDF (15 A4 pages parsed by
  pypdf with kit, step and final text); bundle/CSS contain Playbook panel,
  "Apri in nuova scheda", "Scarica PDF", "Preparo il Playbook" and Italian error
  mappings; sim devices still 0; `/health` ok.
- Infra note: the Dockerfile default remains the local fallback path; to use
  MagicBox RustFS the Portainer stack environment must set
  `PLAYBOOK_STORAGE_BACKEND=s3`, `PLAYBOOK_S3_ACCESS_KEY`,
  `PLAYBOOK_S3_SECRET_KEY` (endpoint/region/bucket/prefix/CA already have
  MagicBox defaults); Neeskens/Cruyff own the bucket and stack environment.
- **Live S3 verification (2026-12-18, after Neeskens infra work)**: dedicated
  RustFS bucket `device-manager-playbooks` created with a scoped app user
  restricted to `device-manager/playbooks/*` (Get/Put/Delete only); Portainer
  stack environment carries `PLAYBOOK_STORAGE_BACKEND=s3` plus the access/secret
  keys (vault + Portainer only, never chat/repo/logs) and the compose mapping
  (`a223ffa`) passes them to the container; all 4 stack services healthy.
  Live API calls against `https://magicbox.local/device-manager`:
  - ESP8266 1.0.0 project `Serra intelligente S3` (then MicroPython before
    the C11 bare-metal migration; Playbook validates current C projects the
    same way): `POST
    /api/v1/simulator/playbook` → **201**, revision 1,
    `storage: {backend: "s3", path:
    "s3://device-manager-playbooks/device-manager/playbooks/project-serra-intelligente-s3/0001-b9aba75e9913"}`;
    repeated identical POST → **200 created:false**, same `playbook_id`,
    revision 1 (no extra write);
  - `GET /api/v1/simulator/playbook/{id}` returns the stored manifest with
    `storage.backend == "s3"` and the same `s3://...` path;
  - stored HTML `/view` → **200**, 50,377 bytes, content checks
    `Kit del circuito` / `Passo 1 di` / `Accendi e gioca`, no `<script>`, no
    `http(s)://` URLs, strict inline-style-only CSP + `X-Content-Type-Options:
    nosniff`;
  - stored PDF `/pdf` → **200**, 56,571 bytes `%PDF-`, 11 A4 pages parsed by
    pypdf with project/kit/final text, attachment filename
    `playbook-serra-intelligente-s3-r1.pdf`;
  - changing the LED colour and posting again → **201**, new `playbook_id`,
    revision 2, `storage: {backend: "s3", path:
    "s3://device-manager-playbooks/device-manager/playbooks/project-serra-intelligente-s3/0002-7aaadcea029c"}`;
    both revisions remain retrievable (view/pdf 200); files recorded:
    `manifest.json`, `kit.json`, `playbook.html`, `playbook.pdf`;
  - `/health` ok; simulator virtual devices 0. No credentials are stored in
    the app code, database, manifest or logs; the live DB was reset by
    Neeskens before this check (0 Playbooks), and these two verified revisions
    are the first live S3 Playbook snapshots. Latest details are also recorded
    in `.docs/m3-test-evidence.md`.


## Passi di montaggio illustrati con fori reali (2026-12-19)

Feedback owner seq5494: il Playbook live mostrava una breadboard astratta, etichette
sovrapposte, il termine inglese `ASSEMBLY` e nessuna indicazione di dove infilare
i piedini (es. pulsante). Corretto in generazione, HTML, PDF e copy.

- **Layout dal circuito**: `build_circuit_layout` legge gli `occupant` dei fori
  della breadboard salvati dal simulatore e risolve i fori reali di resistore,
  LED e pulsante (`C4`/`C11`, `C20`/`C22`, `C14`/`C17` nello starter). Se un
  componente collegato non è ancora innestato, il Playbook propone fori liberi
  coerenti con il passo 15 px del simulatore; i fili che partono da un pin
  innestato usano un foro libero della stessa colonna (`A4`, `A11`, `A14`, ...)
  come su una breadboard fisica, mentre i fili verso la scheda usano i pin reali
  (`3V3_2`, `GND3`). Lo starter live produce i passi filo `3V3_2 → A4`,
  `A11 → A14`, `A17 → A20`, `A22 → T-15`, `T-1 → GND3`.
- **Card “Dove va …” e vista ingrandita**: ogni passo di posizionamento ha ora
  una card ambra con titolo (`Dove va il pulsante`), pill numerate con foro,
  ruolo e coordinata (`1 C14 · Piede 1 · riga C, colonna 14`) e nota semplice;
  sotto, un SVG dedicato ingrandisce le colonne interessate della breadboard con
  numeri in alto, lettere di riga a sinistra, fori reali, strisce ambra
  tratteggiate, anelli bersaglio e il componente già innestato con terminali
  argentati nei fori (pulsante, LED con `+`/`−`, resistore beige con bande
  colore). Nessuna etichetta copre i fori bersaglio. Il disegno d'insieme dei
  passi supporti/fili/controllo mostra scheda e breadboard reali, fori, pin
  usati della scheda, componenti innestati ed evidenzia il filo nuovo e i fori
  di destinazione; le etichette dei componenti sono alternate se vicine.
- **Copy italiana**: fasi `Preparazione`/`Montaggio`/`Controllo finale` (niente
  `ASSEMBLY`/`Assembly`/`Inspection`), `Pulsante a pressione` al posto di
  `Pulsante momentaneo (NA)`, titoli `Inserisci il resistore 220 Ω nella
  breadboard`, `Inserisci il LED rosso nella breadboard`, `Inserisci il
  pulsante nella breadboard`, istruzioni con i fori esatti, consiglio che spiega
  la striscia verticale (`C14`/`A14`), passo di controllo con i fori montati.
- **Guida breadboard**: SVG aggiornato con 10 righe A–J, 30 colonne numerate,
  gola centrale, binari `+`/`−`, colonna 12 evidenziata e tre regole in card.
- **PDF**: lo step renderizza la stessa card “Dove va …” e una vista ingrandita
  vettoriale della breadboard con fori, coordinate, componente innestato e
  didascalia; il disegno d'insieme usa scheda, breadboard, pin e componenti
  reali. Testo estratto verificato con `pypdf`.
- **Revisioni**: `PLAYBOOK_RENDER_VERSION = 2` entra in `content_hash` (manifest `render_version: 2`), così le istanze già salvate in MagicBox storage con il vecchio rendering vengono rigenerate alla prima apertura invece di riutilizzare l’HTML precedente.
- **Test**: nuovo test backend sul circuito starter montato (fori `C4`/`C11`,
  `C14`/`C17`, `C20`/`C22`, ruoli, coordinate filo, card, SVG ingrandito, HTML
  senza `ASSEMBLY`, PDF con `Dove va il pulsante`/`C14`/`C17`); aggiornati i
  test kit/titoli. Suite **224 Python** e **147 frontend in 12 file** verdi;
  Ruff/ESLint/typecheck/build/base-path puliti. Verifica visiva nel browser
  locale del Playbook HTML (1265×715, passi resistore/LED/pulsante e passo filo)
  e del PDF a pagina 7 (passo pulsante) senza sovrapposizioni né troncamenti.
- **Verifica live (commit `1af4ddf`, backend rideplicato; bundle frontend invariato `index-B2Xw9zgC.js`)**: `POST /api/v1/simulator/playbook` con lo starter montato ESP8266 (`C4`/`C11`, `C14`/`C17`, `C20`/`C22`) → **201**, `playbook_id 98c5311e-c9ff-4973-8e53-fb98982d4774`, revisione 1, 10 passi, 10 pezzi. HTML live 392.016 byte contiene `Dove va il pulsante`, `Piede 1 · riga C, colonna 14`, `NUOVO · Pulsante a pressione`, 3 scene `placement-scene`, `Vista ingrandita`, `foro C14`, `foro A4`, `Montaggio`; assenti `ASSEMBLY` e `Pulsante momentaneo`. Manifest: passo pulsante `Inserisci il pulsante nella breadboard`, coordinate `Piede 1 → foro C14`/`Piede 2 → foro C17`, `dove.holes` `C14`/`C17`; passo filo `3V3_2 → A4` con istruzione `nel pin 3V3_2 della scheda ESP8266` e `nel foro A4 (stessa colonna di C4, gamba 1)`. PDF live 690.490 byte, 14 pagine, contiene `Dove va il pulsante`, `C14`, `C17`, `Pulsante a pressione`; assente `ASSEMBLY`. `/health` 200.
