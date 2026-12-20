# Hardware and firmware catalog with device compatibility

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner request.

## Requirement

- Hardware table loaded by the operator: `code` (e.g. `ESP32_2018`),
  `description`, `active` flag.
- Firmware table loaded by the operator: `hardware_id` (FK hardware),
  `version` (e.g. `1.0.0`), `description`, `active` flag.
- A device whose RobotFile contains hardware/firmware that is not compatible
  or not accepted by the system is rejected and never inserted in the devices
  table.
- Enabling/disabling hardware/firmware re-runs the same check on all devices:
  incompatible devices are disabled and can be filtered out of the device
  table.
- The user can change the `active` flag but cannot change compatibility;
  compatibility is computed by the system and read-only.

## Data model

Migration `0004_hardware_firmware`:

- `hardware`: `id` UUID PK, `code` unique 2-64 chars
  (`[A-Za-z0-9][A-Za-z0-9_-]{1,63}`), `description` 0-512 chars,
  `active` bool, timestamps.
- `firmware`: `id` UUID PK, `hardware_id` FK -> `hardware.id` (cascade),
  `version` SemVer (`MAJOR.MINOR.PATCH`), `description`, `active` bool,
  timestamps; unique `(hardware_id, version)`.
- `devices.compatibility_disabled` bool: remembers that the system disabled a
  device due to incompatibility (separate from an operator manual disable).

RobotFile hardware validation now accepts catalog-style codes such as
`ESP32_2018` in addition to legacy `esp32`/`rpi_pico`; enrollment and
re-registration resolve `robotfile.hardware` by exact `hardware.code` and
`robotfile.firmware_version` by exact firmware `version` for that hardware.

## Enforcement

Compatibility requires an **active** hardware row and an **active** firmware
row for that hardware/version.

- **Enrollment:** after RobotFile parsing, `robotfile_compatibility_error`
  checks the catalog before any device/descriptor/credential insert. Missing
  hardware, inactive hardware, missing firmware or inactive firmware returns
  `status: rejected` with `error.code: invalid_robotfile` and path `hardware`
  or `firmware_version`; no device, descriptor or token is created and only a
  sanitized rejected message row is logged.
- **Re-registration:** the same check runs before storing a new descriptor;
  unknown/inactive hardware or firmware is rejected with no descriptor/device
  metadata change.
- **Startup and catalog create/update:** API startup and every
  hardware/firmware POST or PATCH run `reconcile_device_compatibility` over all
  devices (startup failure due to unavailable DB is logged and does not block
  `/health`):
  - compatible -> incompatible: device status becomes `disabled`, online false,
    and `compatibility_disabled=true`;
  - incompatible -> compatible and previously auto-disabled: device returns
    `active` but stays offline until a fresh valid contact (same gate as manual
    re-enable);
  - a manually disabled compatible device stays disabled.
- **Device status API:** enabling an incompatible device (`PATCH /devices/{id}`
  `status=active`) is refused with 409 `device_incompatible`; commands are also
  refused with 409 `device_incompatible` if incompatible.
- **Read-only compatibility:** API responses expose device `compatible` as a
  computed boolean; write payloads (`hardware`, `firmware`, device PATCH)
  reject a `compatible` field (`extra="forbid"`, 422 `invalid_request`). The
  console displays compatibility as read-only text/badge with no editable
  control; only `Attivo` is togglable for catalog rows.

## Seed fixtures (migrations `0005`, `0006`, `0007`)

Migrations `0005_catalog_fixtures` and `0006_newer_espressif_fixture` load the
starter hardware rows with deterministic UUIDs. Migration
`0007_firmware_versions_1_0_0` sets the catalog firmware numbering requested by
the owner: **every hardware starts at `1.0.0`**, then `1.1.0`. Upstream release
provenance remains mapped in the migration docstring, descriptions (release
date) and this table:

| Hardware | Catalog firmware | Upstream release | Published | Official source |
| --- | --- | --- | --- | --- |
| `ESP8266` | `1.0.0` | ESP8266 Arduino Core 2.3.0 | 2016-06-23 (< 2017) | <https://github.com/esp8266/Arduino/releases/tag/2.3.0> |
| `ESP8266` | `1.1.0` | ESP8266 Arduino Core 3.1.2 | 2023-03-20 (latest observed) | <https://github.com/esp8266/Arduino/releases/tag/3.1.2> |
| `RPI_PICO` | `1.0.0` | Raspberry Pi Pico SDK 1.0.0 | 2021-01-20 | <https://github.com/raspberrypi/pico-sdk/releases/tag/1.0.0> |
| `RPI_PICO` | `1.1.0` | Raspberry Pi Pico SDK 2.3.1 | 2026-09-04 (latest observed) | <https://github.com/raspberrypi/pico-sdk/releases/tag/2.3.1> |
| `ESP32_C3` | `1.0.0` | ESP-IDF v5.5.1 | 2025-09-01 | <https://github.com/espressif/esp-idf/releases/tag/v5.5.1> |
| `ESP32_C3` | `1.1.0` | ESP-IDF v6.1.1 | 2026-11-16 (latest observed) | <https://github.com/espressif/esp-idf/releases/tag/v6.1.1> |

Hardware descriptions:

- **ESP8266** (`ESP8266EX` Wi-Fi SoC, released 2014) — Espressif product page
  <https://www.espressif.com/en/products/socs/esp8266>. `ESP8286` in the
  request was treated as the real ESP8266 part.
- **RPI_PICO** (Raspberry Pi Pico, RP2040, launched January 2021) — Raspberry
  Pi product page <https://www.raspberrypi.com/products/raspberry-pi-pico/>.
- **ESP32_C3** (Espressif ESP32-C3 RISC-V Wi-Fi 4 + Bluetooth 5 (LE) SoC,
  current Espressif Wi-Fi MCU family) — official product page
  <https://www.espressif.com/en/products/socs/esp32-c3>.

All six firmware rows are active, descriptions include the upstream release
date, and RobotFile compatibility requires the exact catalog firmware version
(`1.0.0` or `1.1.0`) for the matching hardware. Legacy live devices using
`esp32` / `1.0.0` remain incompatible because ESP32 is not part of these
fixtures.

## API

- `GET/POST /api/v1/hardware`, `PATCH /api/v1/hardware/{id}` — fields `code`,
  `description`, `active`; `code` is immutable after creation (PATCH with
  `code` returns 422 `invalid_request`), PATCH updates `description`/`active`;
  duplicate code 409 `hardware_exists`; invalid code 422 `invalid_code`.
- `GET/POST /api/v1/firmware`, `PATCH /api/v1/firmware/{id}` — fields
  `hardware_id`, `version`, `description`, `active`; `hardware_id` and
  `version` are immutable after creation (PATCH with `version` returns 422
  `invalid_request`), PATCH updates `description`/`active`; response also
  carries `hardware_code`; list is ordered naturally by hardware and version
  (`1.2.0` before `1.10.0`); duplicate `(hardware_id, version)` 409
  `firmware_exists`; invalid SemVer 422 `invalid_version`; missing hardware 404
  `hardware_not_found`.
- `GET /api/v1/devices` adds computed `compatible` per item and optional
  `compatible=true|false` filter; hardware filter validates against catalog
  codes.
- CSRF/same-origin rules apply to all POST/PATCH operations as everywhere else;
  audit logs record operator actor for catalog mutations and reconciliation.

## Console

- `/hardware` (`HardwarePage`): list table (Codice, Descrizione, Attivo), form
  to add a hardware row, active toggle button calling PATCH, read-only notice
  that compatibility is computed.
- `/firmware` (`FirmwarePage`): list table (Hardware, Versione, Descrizione,
  Attivo), form to add firmware linked to selected hardware, active toggle,
  read-only notice.
- Navigation adds **Hardware** and **Firmware** links.
- `/devices`: read-only compatibility label under status and new
  **Compatibilità** filter (Tutti / Compatibili / Non compatibili); the
  hardware filter lists catalog codes observed on devices (plus legacy labels).
- `/devices/:id`: read-only **Compatibilità** summary field and warning banner
  for incompatible devices; manual enable is disabled while incompatible.

## Verification

- `tests/test_catalog.py`: CRUD/validation/read-only compatible, enrollment
  rejection for unknown hardware, missing firmware, inactive hardware/firmware,
  re-registration rejection without new descriptor, toggle sweep disabling and
  restoring devices, manual disabled preserved, compatibility filter, reconcile
  idempotency.
- `tests/test_migrations.py`: new tables/columns present.
- `tests/test_descriptor.py`: `ESP32_2018` hardware code accepted.
- Frontend: `HardwarePage.test.tsx`, `FirmwarePage.test.tsx`,
  `DevicesPage.test.tsx` compatibility filter/read-only label,
  `DevicePage.test.tsx` read-only incompatibility state.
- Suites: **209 Python tests**, **71 frontend tests in 10 files**; ruff, eslint,
  typecheck and builds green.

## Live verification (2026-12-18)

- Deployed commits `e218d88`, `d52b4d0`, `9e46315`, `5eabf85`; console `HEAD`
  returns `200`; bundle `index-D3ZaAIcR.js` / `index-CUtRAIAK.css` contains
  `Catalogo piattaforma`, `Nuovo hardware`, `Aggiungi hardware`,
  `Nuovo firmware`, `Aggiungi firmware`, `Compatibilità`, `Non compatibile`,
  the read-only active/compatibility notices and `.catalog-toggle`,
  `.compat-meta`, `.catalog-form` styles.
- `GET /api/v1/hardware` and `GET /api/v1/firmware` return `200`
  `{"items":[],"total":0}`: tables migrated and left empty for the owner to
  load.
- Startup reconciliation ran on the two existing live devices (legacy
  `esp32`/`1.0.0`, catalog empty): both now `status=disabled`,
  `compatible=false`, `online=false`; `GET /api/v1/devices?compatible=false`
  returns both, `?compatible=true` returns 0.
- Safe probes: invalid hardware POST `422 invalid_code`, missing firmware PATCH
  `404 firmware_not_found`, POST without CSRF `403`; catalog remains empty
  (no test rows inserted on live).

## Live verification of seeded fixtures (2026-12-18, build #40)

- Deployed `f43ee43` (merge `6259058` plus Neeskens fix aligning the M3 soak
  dashboard coverage test with the BI namespace; build #40 SUCCESS), live
  bundle `index-DfQn0wuY.js` / `index-U45dhOFG.css`.
- `GET /api/v1/hardware` returns **2** active rows with deterministic IDs:
  `ESP8266` (`Espressif ESP8266EX Wi-Fi SoC (released 2014)`) and `RPI_PICO`
  (`Raspberry Pi Pico (RP2040, launched 2021)`).
- `GET /api/v1/firmware` returns **4** active rows:
  `ESP8266` `2.3.0` (`2016-06-23`) and `3.1.2` (`2023-03-20`), `RPI_PICO`
  `1.0.0` (`2021-01-20`) and `2.3.1` (`2026-09-04`).
- Device hardware filter accepts both fixture codes: `?hardware=ESP8266` and
  `?hardware=RPI_PICO` return `200` with `total: 0` (no fixture devices
  created). The two legacy live devices (`esp32` / `1.0.0`) remain `disabled`
  and `compatible=false`, as ESP32 is not part of these fixtures.
- `/health` is `ok` (database ok, queue ok, worker alive).

## Newer Espressif fixture (migration `0006_newer_espressif_fixture`)

Owner asked for a newer version alongside `ESP8266EX (released 2014)`.
Espressif has not published a newer ESP8266EX silicon revision or release date;
the ESP8266EX remains the current ESP8266 part. Migration
`0006_newer_espressif_fixture` adds the current RISC-V family hardware
`ESP32_C3`; migration `0007_firmware_versions_1_0_0` numbers its firmware from
`1.0.0`:

- **Hardware `ESP32_C3`**: "Espressif ESP32-C3 RISC-V Wi-Fi 4 + Bluetooth 5
  (LE) SoC (current Espressif Wi-Fi MCU family)".
- **Firmware `1.0.0`**: catalog version for ESP-IDF v5.5.1 (2025-09-01).
- **Firmware `1.1.0`**: catalog version for ESP-IDF v6.1.1 (2026-11-16, latest
  official ESP-IDF release observed).

## Firmware version numbering (migration `0007_firmware_versions_1_0_0`)

Owner directive: firmware versions must start at `1.0.0` rather than upstream
major numbers such as `2.3`, `3.1`, `5.5` or `6.1`. Migration `0007` renumbers
the six seeded firmware rows in place (keeping deterministic IDs, hardware
links, active state and source release dates) so every hardware shows
`1.0.0` first and `1.1.0` second. The migration test verifies for each hardware
exactly `["1.0.0", "1.1.0"]`, active state, source dates in descriptions and
RobotFile compatibility for all six catalog versions.

### Live verification

- Historical live checks before renumbering: build #40 at `f43ee43` showed 2
  hardware / 4 firmware rows (upstream-numbered), and `dcf8886` showed 3
  hardware / 6 firmware rows including `ESP32_C3`.
- Final live verification after migration `0007` (deploy `93e362a`):
  `/api/v1/firmware` returns 6 active rows, and each of `ESP8266`, `RPI_PICO`
  and `ESP32_C3` exposes exactly `1.0.0` and `1.1.0`:
  - `ESP32_C3` `1.0.0` / `1.1.0` — ESP-IDF releases 2025-09-01 / 2026-11-16
  - `ESP8266` `1.0.0` / `1.1.0` — Arduino Core releases 2016-06-23 / 2023-03-20
  - `RPI_PICO` `1.0.0` / `1.1.0` — Pico SDK releases 2021-01-20 / 2026-09-04
  All hardware filters return `200` (total 0), console `200`, `/health` ok
  (database/queue/worker). No device rows were added.


## Firmware mnemonic code and fixture cleanup (2026-12-18)

Owner request: keep only two hardware fixtures (`ESP8266` — the real Espressif
ESP8266EX, "ESP8286" accepted typo — and `RPI_PICO`, Raspberry Pi Pico), one
firmware `1.0.0` per hardware, and add a `code` field to the firmware table
containing a 6-character alphanumeric mnemonic.

- Migration `0010_firmware_code_fixtures` adds `firmware.code` (String(6),
  NOT NULL, unique constraint `uq_firmware_code`, unique index
  `ix_firmware_code`), backfills/normalizes the fixture mnemonics (`ESP826`
  for ESP8266 1.0.0, `RPICO1` for RPI_PICO 1.0.0), removes firmware versions
  other than `1.0.0` and removes all hardware other than `ESP8266`/`RPI_PICO`
  (including `ESP32_C3` and its firmwares). Downgrade drops the column and
  restores the 0007 fixture set.
- Catalog API: `FirmwareItem` returns `code`; `POST /api/v1/firmware` requires
  `code` (trimmed, uppercased, `^[A-Z0-9]{6}$`) with Italian diagnostics:
  422 `invalid_firmware_code` for wrong length/charset, 409
  `firmware_code_exists` for duplicate code, plus existing `firmware_exists`
  for duplicate hardware/version. `PATCH` accepts only `description`/`active`;
  `code` is immutable (extra field → 422 `invalid_request`).
- Frontend `/firmware`: table adds sortable **Codice** column, search includes
  code, form adds required **Codice** input (maxlength 6, uppercase
  normalization, help text `6 caratteri alfanumerici (A-Z, 0-9)`, 5-column
  aligned grid responsive at 900/560 px); API error messages added for invalid
  and duplicate code.
- Fixture result: 2 hardware (`ESP8266`, `RPI_PICO`) and 2 firmware
  (`ESP826`, `RPICO1`, both `1.0.0`, both active).


## MOCK hardware, firmware and single test device (2026-12-18)

Owner request: add hardware `MOCK` and firmware `MOCK` associated with one
test device used to verify the application.

- Migration `0011_mock_test_fixture` adds:
  - Hardware `MOCK` (id `11111111-1111-4111-8111-111111111104`, active,
    description marks it as virtual test-lab hardware with no real board).
  - Firmware code `MOCK01`, version `1.0.0` (linked to hardware `MOCK`, active,
    description `Firmware MOCK 1.0.0 ... C11 bare-metal`). The 6-character code
    follows the firmware code contract; version stays SemVer `1.0.0`.
  - Exactly one seeded registry device `Device test MOCK` (`hardware_uid`
    `mock-test-001`, id `55555555-5555-4555-8555-555555555501`, hardware
    `MOCK`, firmware `1.0.0`, active, offline state) with RobotFile v1 version 1
    (id `...5502`, name `mock-test-device`, telemetry channel with temperature
    and relay_on, commands `set_relay` and `read_sensor`). Content hash matches
    the canonical parsed YAML.
- The simulator automatically exposes template `MOCK:1.0.0` (language `c`,
  static RobotFile literal, compiles successfully with the virtual C compiler).
- Downgrade `0011` removes the seeded device (and its descriptor/state/
  dependent rows), then the `MOCK01` firmware and `MOCK` hardware, returning
  to the 2-hardware/2-firmware catalog of `0010`.


## CRUD completo, codice in prima colonna e Scarica Boilerplate (2026-12-18)

Implementata la specifica UI/UX `ui-ux-catalog-admin.md` e l'ADR-0011.

- **Backend CRUD**: `DELETE /api/v1/hardware/{id}` e `DELETE /api/v1/firmware/{id}`
  restituiscono `204` per righe non referenziate; se esistono firmware figli o
  dispositivi/descrittori/virtual device collegati rispondono `409
  hardware_in_use` / `firmware_in_use` con dettaglio italiano e conteggi, senza
  cancellazioni a cascata. Messaggio per voci già disattivate: `È già
  disattivato: rimuovi prima i riferimenti.`. `PATCH` resta limitato a
  `description`/`active`; codice, hardware e versione restano immutabili.
- **Boilerplate ZIP**: `GET /api/v1/firmware/{id}/boilerplate` genera al volo
  `application/zip`, `Content-Disposition: attachment;
  filename="boilerplate-<CODICE>-<versione>.zip"`, `Cache-Control: no-store`.
  Dal 2026-12-20 (ADR-0012) è lo stesso pacchetto di **Esporta progetto** del
  simulatore, generato da `app/firmware_package.py` con il template
  `templates/firmware-project/` (copiato anche nell'immagine Docker): `AGENTS.md`,
  `README.md`, `Makefile` (`help` default, `doctor`/`build`/`flash`/`run`/`clean`,
  `HW=ESP8266|RPI_PICO|MOCK`), `project.json`, `robotfile.yaml`, `.docs/`,
  `.agents/skills/`, `.vscode/`, `src/main.c`, `src/robotfile.h`, `src/bsp.c`,
  `include/bsp.h`, `include/broker_config.h`. I file di progetto sono quelli di
  un nuovo progetto simulatore per la scheda del firmware; nessun segreto,
  nessun IP fisso, placeholders tutti risolti. Errore template mancante: `500
  boilerplate_template_unavailable`.
- **Frontend**: entrambe le pagine hanno CRUD inline completo (creazione,
  modifica con campi identitari bloccati/lucchetto, guard modifiche non salvate,
  annullamento con Esc, eliminazione con pannello `role="alertdialog"`, focus
  iniziale su `Annulla`, errore 409 e azione `Disattiva invece`), switch di
  riga `role="switch"`, colonna `Azioni` non ordinabile e sticky. Firmware:
  `Codice` prima colonna e ordinamento predefinito crescente, form con `Codice`
  per primo, pulsante `Scarica Boilerplate` per riga con stato
  `Preparazione…`, download blob, toast di successo e toast errore con
  `Riprova`. API client: `deleteHardware`, `deleteFirmware`,
  `downloadFirmwareBoilerplate` con parsing sicuro del filename e fallback.
- **Test**: **218 Python** (inclusi 4 nuovi test delete/409/ZIP/template
  mancante) e **113 frontend in 10 file** (CRUD, guard, 409, download, toast
  errore, prima colonna/azioni non ordinabili) verdi; ruff/format/ESLint/
  typecheck/build/base-path puliti. Nessuna modifica DB/migrazioni/infra/Gate P.

## Live deploy note (2026-12-18)

Deployed bundle `index-CAEaRSed.js` includes the full CRUD UI, `Codice` first
column, `Scarica Boilerplate` download and aligned catalog form. Live ZIP for
ESP826 contains 19 files (C11 firmware, static RobotFile, multi-hardware
Makefile, AGENTS.md, skills, docs); CRUD smoke passed with cleanup and the
three fixture hardware/firmware rows remain intact. Build #99 failed on a raced
simulator test, fixed in `20e24ee` by waiting for the async project load before
reading the wire baseline.
