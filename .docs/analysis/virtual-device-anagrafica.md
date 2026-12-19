# Virtual Devices in the Device Registry — `is_virtual` and Creation UX

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Virtual device classification, registry properties, promotion flow and UI |
| Version | 1.0 |
| Date | 2026-12-18 |
| Author | Krol (Software Analyst) |
| Status | **Binding specification** for Rep/Frontend and backend |
| Verified against | `origin/main` `f47044f` |
| Related | `circuit-simulator.md`, `circuit-simulator-ux.md`, `functional-technical-analysis.md` |

## 1. Finding

The current simulator panel (`frontend/src/pages/SimulatorPage.tsx`) presents a
`Virtual device` card with:

- a global dropdown `Virtual device del progetto` (`#sim-device-select`) that
  lists every simulator device plus `Nessuno (nuovo progetto)`;
- selection that rebuilds the whole project (`handleSelectVirtualDevice` replaces
  name, hardware, firmware, source, circuit and binding) and can discard current
  unsaved work;
- a promotion button that uses the project name automatically.

At the same time:

- `devices` has no `is_virtual` field; virtual status exists only by the
  presence of a `simulator_devices` row and is not exposed by
  `DeviceListItem`/`DeviceDetail` or the Devices page.
- `hardware_uid` (the unique device code, e.g. `sim-abc123`) is server-generated
  and never shown as an input; firmware code (the six-character catalog code
  such as `MOCK01`) is not shown in the Devices list.
- Promotion is not atomic: `promote_device()` calls `enroll()`, which commits the
  `devices` row, and only afterwards adds and commits `simulator_devices`. A
  failure between the two commits leaves a registered non-virtual device
  without simulator data.

The dropdown mixes two different concepts (opening an existing project and
creating/identifying a device), hides the device properties that the registry
actually needs, and makes the registry classification implicit.

## 2. Binding data model

`devices` is the single registry/anagrafica for real and virtual devices.
Virtual devices keep their simulator-only payload in the existing
`simulator_devices` extension table (1—0..1).

```mermaid
erDiagram
  DEVICES ||--o| SIMULATOR_DEVICES : "simulator extension (optional)"
  DEVICES {
    uuid id PK
    string hardware_uid UK "Codice dispositivo"
    string name
    string hardware "catalog code"
    string firmware_version "catalog version"
    boolean is_virtual "0/1, immutable"
    string status
  }
  SIMULATOR_DEVICES {
    uuid id PK
    uuid device_id FK,UK
    string code "C firmware source"
    json circuit
    string compiled_checksum
    string flashed_checksum
  }
  HARDWARE ||--o{ DEVICES : "hardware code"
  FIRMWARE ||--o{ DEVICES : "hardware + version"
```

### 2.1 `is_virtual`

- Logical field in `devices`: `is_virtual (0/1)`.
- Physical storage: `BOOLEAN NOT NULL DEFAULT FALSE` in PostgreSQL, exposed as
  JSON boolean `is_virtual` (consistent with `online`, `compatible`, `active`).
- `1` = device created and managed by the circuit simulator; it has a matching
  `simulator_devices` row. `0` = any other registry device (MQTT enrollment,
  fixtures).
- Classification is **immutable after creation**. `DevicePatchRequest` remains
  status-only and must reject `is_virtual` (422 `invalid_request`).
- Invariant: `Device.is_virtual == true` iff a `SimulatorDevice` row references
  the device. Creation and extension insert happen in the same transaction.
- Migration `0012_device_is_virtual`:
  - add the column with server default `false`, not null;
  - backfill `is_virtual = true` for every `devices.id` present in
    `simulator_devices` (existing simulator devices);
  - leave all other devices `false`, including the MQTT-enrolled `Device test
    MOCK` fixture (it is a registry test double, not a simulator project);
  - add an index on `is_virtual` if the filter is applied in SQL; downgrade drops
    the index and column.
- Do not persist a second virtual flag elsewhere; queries that need simulator
  details join/use `simulator_devices`.

### 2.2 Registry properties (device identity card)

Every device exposes and shows:

- **Nome dispositivo** — `devices.name`, required, 1..128 characters.
- **Codice dispositivo** — `devices.hardware_uid`, unique, 8..64 characters
  `[A-Za-z0-9_-]`. This is the code shown in the list and used by MQTT
  identity/topics. For simulator promotion it is editable at creation.
- **Tipo** — `Reale` (`is_virtual=false`) or `Virtuale` (`is_virtual=true`).
- **Hardware** — catalog hardware code (`devices.hardware`), label resolved from
  the catalog.
- **Firmware** — catalog version (`devices.firmware_version`) plus **Codice
  firmware** resolved from the `firmware` catalog row `(hardware, version) ->
  code` (e.g. `MOCK01`). The catalog code is immutable, so it is derived and not
  duplicated in `devices`.
- **Stato** — existing active/disabled/online/offline/compatible fields.

## 3. Virtual device creation and simulator UX

### 3.1 Remove the project dropdown

- Remove the `Virtual device del progetto` dropdown from the simulator panel.
- Remove the global virtual-device target dropdown from `FlashWizard` as well:
  the Flash target is the device bound to the project; if none is bound, the
  wizard uses the same creation form and creates the virtual device first.
- No simulator control reloads a different project implicitly from a global
  list. Opening an existing virtual device in the simulator happens explicitly
  from the Devices page/details (`Apri nel simulatore`) using a route parameter
  such as `/simulator?virtual=<simulator_device_id>`; the simulator loads that
  project on entry and keeps the normal project editing/validation flow.
- `project.virtualDeviceId` remains the internal project binding only; it is not
  rendered as a list of all devices.

### 3.2 Creation form (project not yet bound)

The `Virtual device` panel shows a compact form with catalog-backed properties:

| Field | Control | Rules |
|-------|---------|-------|
| Nome dispositivo | text input, prefilled from project name | required, 1..128, trimmed |
| Codice dispositivo | text input (`hardware_uid`) | required in UI, prefilled with generated `sim-<12 hex>` suggestion, editable; 8..64 `[A-Za-z0-9_-]`; uniqueness checked server-side |
| Hardware | select of active hardware with an active simulator template | source of truth is the project template selector; prefilled from project |
| Firmware | select of active firmware templates for the selected hardware | prefilled from project; selecting a pair loads the matching C11 template and static RobotFile |
| Codice firmware | read-only field | resolved from firmware catalog (e.g. `MOCK01`), shown next to firmware version |
| Tipo | read-only badge/field | `Virtuale` |

- Hardware/Firmware selects and the existing project template control edit the
  same `project.hardware` / `project.firmwareVersion` state. Changing them
  reloads the C11 template/static RobotFile and clears the previous compilation
  result, exactly like the current template selector; there is no duplicated
  hidden copy.
- If a device is already bound, hardware/firmware/code fields are read-only
  identity data; changing template/code makes the project divergent and must
  prompt to create a new virtual device (or unbind), never silently leave a
  mismatched binding.
- Primary action: `Crea dispositivo virtuale`.
- Inline Italian validation errors; do not rely on browser alert boxes. Examples:
  - `Il codice dispositivo deve avere 8–64 caratteri tra lettere, numeri, - e _.`
  - `Esiste già un dispositivo con questo codice.`
  - hardware/firmware not active or not compatible: existing Italian
    compatibility error; creation blocked, no device row inserted.
- On success the panel switches to the bound-device summary (Nome, Codice
  dispositivo, badge/field Tipo Virtuale, Hardware, Firmware, Codice firmware,
  Stato) with the existing simulator actions (heartbeat, telemetry, RUN/STOP
  state, recent messages) and a link `Apri in Dispositivi`.
- Show the properties in the form even though hardware/firmware arrive
  prefilled: the user sees exactly what will appear in the Devices list before
  pressing create.

### 3.3 Devices list and detail

- Devices list columns keep the current compact layout and show:
  - **Dispositivo**: name, explicit `Virtuale`/`Reale` badge, `Codice
    dispositivo` (`hardware_uid`) chip with an accessible label;
  - **Hardware**: catalog code/label;
  - **Firmware**: version plus **Codice firmware** (e.g. `MOCK01`) when
    available;
  - **Stato**, **Ultimo contatto**.
- Add filter **Tipo**: `Tutti` / `Reali` / `Virtuali`, sent as
  `GET /api/v1/devices?is_virtual=true|false`.
- Device detail shows `Tipo`, `Codice dispositivo`, Hardware, Firmware + Codice
  firmware. For virtual devices it shows a link `Apri nel simulatore`
  (`/simulator?virtual=<simulator_device_id>`).
- Verify layout and no overflow at 1280×720, 1024×768, 768×1024, 390×844; avoid
  adding a wide sixth column if a badge/filter keeps the table within its
  container.

## 4. API and backend contract

### 4.1 Device endpoints

- `DeviceListItem` / `DeviceDetail`: add mandatory `is_virtual: boolean`; add
  `firmware_code: string | null` (catalog lookup, `null` if no matching catalog
  row).
- `DeviceDetail`: add `simulator_device_id: uuid | null` for virtual devices
  (used by the simulator link); `null` for real devices.
- `GET /api/v1/devices`:
  - new optional query `is_virtual: boolean` (`true`/`false`, also accepts
    `1`/`0` through FastAPI boolean parsing; invalid value returns 422
    `invalid_query`);
  - filter applied together with existing filters, before pagination/sort;
  - response `is_virtual` consistent in list and detail;
  - existing devices API behavior and defaults unchanged when filter is absent.
- `DevicePatchRequest` remains `{ "status": ... }`; `is_virtual` is immutable and
  rejected if supplied (`extra="forbid"`).
- Firmware code lookup uses the compatibility map/catalog query already loaded by
  the device service; no N+1 per row.

### 4.2 Virtual device creation

- Extend `SimulatorPromoteRequest` with optional `hardware_uid` (Codice
  dispositivo; trim; validate 8..64 `[A-Za-z0-9_-]`). If omitted/empty, generate
  `sim-<12 hex>` as today.
- Validate uniqueness before enrollment; duplicate returns **409**
  `device_code_conflict` with Italian detail (`Esiste già un dispositivo con
  questo codice.`). Invalid format returns **422** `invalid_device_code`.
- `SimulatorDeviceItem` includes `is_virtual: true` and the displayed
  hardware/firmware/firmware code identity fields consistent with the registry.
- **Atomic promotion**: `promote_device()` must create the `Device` (with
  `is_virtual=true`), `RobotFileVersion` descriptor, `DeviceCredential`,
  `DeviceState`, enrollment message/dedupe record and `SimulatorDevice` row in
  **one database transaction**. Do not call the committing `enroll()` helper and
  commit twice. Extract the shared enrollment internals or add an internal
  non-committing mode used by promotion. Any failure (including duplicate code or
  simulator row insert error) rolls back everything; no real/false device row is
  left orphaned.
- MQTT/real enrollment keeps `is_virtual=false` default. A virtual device code
  cannot be enrolled again via MQTT (existing `already_enrolled` behavior).
- Add firmware code resolution to simulator template/list views where the UI
  needs it; keep one catalog lookup contract.

## 5. Tests and acceptance criteria

- [ ] Migrations: existing `simulator_devices` rows get `is_virtual=true`; all
      other devices including MOCK fixture remain `false`; downgrade clean.
- [ ] Device list/detail return `is_virtual`, `firmware_code` and (detail)
      `simulator_device_id`; filter `is_virtual=true|false` and combined filters
      work; invalid query returns 422.
- [ ] PATCH device with `is_virtual` is rejected; classification cannot change.
- [ ] Promoting with custom Codice dispositivo persists that code and creates
      device + simulator row + descriptor/credential/state atomically; duplicate
      code returns 409 and leaves no partial rows; invalid format returns 422.
- [ ] Simulated failure after enrollment step leaves zero device/simulator rows
      (transaction rollback test).
- [ ] Simulator UI has no `Virtual device del progetto` dropdown; creation form
      shows Nome, Codice dispositivo, Hardware, Firmware, Codice firmware and
      Tipo Virtuale; create action updates the bound summary and Devices list.
- [ ] Flash wizard has no global virtual-device dropdown; uses bound device or
      the creation form.
- [ ] Devices page shows Reale/Virtuale badge, Codice dispositivo and Firmware +
      Codice firmware; filter Tipo works; virtual detail has `Apri nel
      simulatore`.
- [ ] All copy is Italian; visual/DOM checks at 1280×720, 1024×768, 768×1024 and
      390×844 show no overflow/clipping.
- [ ] Frontend and Python tests green in CI; live verification evidence attached
      before acceptance.

## 6. Handoff notes

- **Rep/Frontend:** `SimulatorPage.tsx` (remove dropdown and handler, add
  creation form/bound summary, route param loading), `FlashWizard.tsx`, simulator
  types/API client, `DevicesPage.tsx`, `DevicePage.tsx`, tests.
- **Rep/Backend:** migration `0012_device_is_virtual`, `Device` model and
  schemas, device list filter/joins, transactional promotion and validation,
  tests.
- **Rijsbergen/docs:** update `circuit-simulator-ux.md` and wireframes to show
  the creation form and identity card, no project dropdown.
- **Krol:** specification; no application code changed by the analyst.
