# Command confirmation simplification and RobotFile view/download

Date: 2026-12-18
Owner: Rep (Lead Dev), following owner feedback.

## Feedback

- Confirmation read "Confermi l'invio del comando read_sensor con parametri {}?":
  empty braces should not be shown at all; simplify the confirmation.
- Wanted a place in the device detail to view and download the RobotFile.

## Changes

- **Confirmation text:** the heading sentence is always
  `Confermi l'invio del comando <name>?`; no "con parametri" or `{}`. When the
  command has actual values, they appear in a separate compact line
  `Parametri: key: value · ...`. Commands with no parameters show no parameter
  line. Command detail also omits the empty "Parametri" block; the descriptor
  command list no longer appends "senza parametri".
- **RobotFile panel on device detail:** visible `RobotFile` card near the top of
  the device page with name, descriptor version and hash prefix; a
  **Scarica RobotFile** link downloads via the existing attachment endpoint
  `GET /api/v1/devices/{id}/descriptors/{descriptor_id}/robotfile`
  (`Content-Disposition` filename, `nosniff`, `no-store`); **Visualizza
  contenuto** opens a native collapsed `<details>` that lazy-loads the stored
  RobotFile with loading, error/retry and focusable scrollable code region.
  The source is always shown verbatim as YAML. Empty state when no active
  descriptor exists.
- **RobotFile is YAML only (owner correction):** download always returns
  `application/yaml; charset=utf-8` with filename
  `<name>-v<version>.robot.yaml`, `nosniff`, `no-store`. Server-side parsing
  serializes parsed JSON payload objects to YAML for `raw_yaml`; JSON text
  documents are rejected as `invalid_robotfile`; legacy JSON rows already
  stored are normalized to YAML when downloaded. Fake-device enroll and
  re-register now send the YAML source text, not the parsed object.
- No secrets or token exposed; API endpoint/schema unchanged.

## Verification

- Backend `tests/test_api.py::test_descriptor_robotfile_download` covers
  YAML download headers, `.robot.yaml` filename, stored content, token absence
  and 404s; `test_descriptor_robotfile_download_normalizes_legacy_json_to_yaml`
  covers conversion of a legacy JSON row to YAML.
- `test_descriptor.py` covers mapping sources stored as YAML, JSON text
  rejection, and legacy JSON normalization; `test_fake_device.py` covers
  fake-device enroll/re-register sending YAML source text.
- Frontend `CommandForm.test.tsx` covers no-params confirmation (no "con
  parametri", no `{}`, no Parametri line) and non-empty parameter line;
  `DevicePage.test.tsx` covers RobotFile card, download link, lazy fetch,
  accessible region, and verbatim YAML rendering; `CommandPage.test.tsx`
  covers omitting empty parameters block.
- Suites: **167 Python tests**, **27 frontend tests in 6 files**; ruff, eslint,
  typecheck and builds (including `VITE_BASE_PATH=/device-manager/`) green.

## Live verification (YAML-only corrective deploy `4a282e1`)

- Console `HEAD` returns `200`; bundle `index-BsAzq6pj.js` contains
  `Scarica RobotFile`, `Visualizza contenuto`, `Confermi l'invio del comando`
  and `Parametri:`, with no `con parametri`, no `.robot.json` and no JSON
  pretty-print helper.
- Live download of the existing descriptor stored from legacy JSON:
  `200 application/yaml; charset=utf-8`,
  `content-disposition: attachment; filename="greenhouse-thermostat-v1.robot.yaml"`,
  `x-content-type-options: nosniff`, `cache-control: no-store`; body is YAML
  (945 bytes, starts `channels:`), parses with the strict YAML 1.2 parser and
  its canonical hash matches the active descriptor hash.
