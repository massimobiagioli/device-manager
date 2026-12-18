# Embedded AI circuit assistant (PydanticAI + DeepSeek)

Date: 2026-12-18
Owner: Rep (Lead Dev), implementing ADR-0010 and the owner request for an
embedded virtual assistant that refines the simulator circuit from a prompt.

## Experience

- The simulator page includes a **Assistente AI** panel above the circuit
  workspace.
- Header badge shows the configured DeepSeek model (from `config/assistant.yaml`)
  or a clear non-configured state. If `DEEPSEEK_API_KEY` is missing the panel
  explains how to configure it in `.env` and disables sending.
- The operator writes a prompt describing the desired circuit or changes and
  can attach one optional file (`.txt`, `.md`, `.pdf`, `.png`, `.jpg`, `.jpeg`,
  `.webp`). `Chiedi proposta` sends prompt + current project snapshot + optional
  file to the backend.
- The result is a **proposal** shown with a plain-language Italian summary,
  notes, model/hardware/firmware summary, widget/wire/code counts and
  compilation verification. Nothing changes until the operator reviews it and
  presses **Applica proposta** (or **Scarta proposta**).
- Applying replaces name, hardware/firmware/language, firmware code and
  circuit (widgets with properties + wires with bends/colours), clears any
  previous compile result and unlinks the old virtual device so the updated
  project must be compiled/promoted again. Project is saved in browser storage
  as usual.

## Configuration

- `config/assistant.yaml` (tracked, non-secret) holds:
  - `provider: deepseek` (the only provider supported now; any other value is
    rejected with a clear configuration error),
  - `model` (settable by the owner; shipped as `deepseek-chat`; e.g.
    `deepseek-reasoner` or other DeepSeek model IDs),
  - `base_url: https://api.deepseek.com`,
  - `timeout_seconds`, `max_output_tokens`, `max_retries`, optional
    `temperature`.
- `ASSISTANT_CONFIG_PATH` overrides the config file location (default
  `config/assistant.yaml`, copied into the runtime image by the Dockerfile).
- The DeepSeek API key is read ONLY from `DEEPSEEK_API_KEY` in the environment /
  git-ignored `.env`; it never appears in the config file, API response, logs
  or UI. If absent, `GET /api/v1/simulator/assistant/status` reports
  `ready: false` and `POST .../propose` returns 503 `assistant_api_key_missing`.
- The live Portainer stack must receive `DEEPSEEK_API_KEY` (infra-owned
  `deploy/stack.yml`/Portainer env); the app reads it automatically.

## Backend

- `app/assistant/config.py`: dedicated YAML config loader/validator.
- `app/assistant/schemas.py`: typed PydanticAI output model (`AssistantProposal`)
  with explicit component/property/port schemas, current-project input model,
  response/status models.
- `app/assistant/validation.py`: server-side authoritative validation (all
  firmware proposals are MicroPython-only with a static top-level
  `ROBOTFILE_YAML` YAML v1 constant extracted via AST; the full simulator
  compatibility validator is shared and enforced in the PydanticAI output
  validator and again in the endpoint):
  - active catalog hardware/firmware pair and template language match;
  - exactly one board widget matching the selected hardware;
  - unique component/wire/bend IDs and supported widget kinds;
  - widget properties restricted per kind, bounded coordinates/values;
  - wire endpoints reference existing components and valid board/widget ports;
    hex colours; max 6 bends per wire;
  - virtual compiler (`compile_firmware`) must pass for proposed code.
  `normalize_proposal` fills defaults (LED red, resistor 220 Ω, button NO, power
  3.3 V, breadboard white, board blue, labels) and keeps wire aliases (`from`/`to`).
- `app/assistant/service.py`: builds a PydanticAI `Agent` with DeepSeek model
  (`DeepSeekChatModel` + `DeepSeekProvider(api_key, base_url)`) and registers a
  PydanticAI output validator; invalid model output raises `ModelRetry` with
  Italian validation errors so the model can correct itself. Final endpoint
  revalidates and compiles with the current DB catalog; proposal-only, never
  creates devices/commands or mutates project data.
- `app/api/assistant.py`:
  - `GET /api/v1/simulator/assistant/status` → provider/model/base_url/ready/
    api_key_configured/error.
  - `POST /api/v1/simulator/assistant/propose` (multipart: `prompt`, `project`
    JSON, optional `file`) → validated proposal + compile summary. Problems use
    RFC 7807 codes mapped to Italian in the frontend.
- Error mapping: missing key/config → 503; auth/quota/rate-limit/provider
  errors → 503/502 with Italian messages; timeout → 504; invalid proposal or
  model retry exhaustion → 422; attachment type/size/OCR problems → 422/413.
- Upload limits: `ASSISTANT_MAX_UPLOAD_BYTES` default 5 MB,
  `ASSISTANT_MAX_EXTRACTED_CHARS` default 20000. The body-limit middleware keeps
  the normal 64 KB cap for every route and allows the bounded upload limit only
  on the assistant propose route. Uploads are read in memory, never persisted.
- Attachments: `.txt`/`.md` UTF-8 text, `.pdf` text extraction with `pypdf`
  (first 50 pages, encrypted/damaged/no-text rejected), images OCR via server
  `tesseract` binary if installed; if `tesseract` is absent the endpoint returns
  a clear Italian `attachment_ocr_unavailable` error (no image bytes ever sent
  to DeepSeek). Text is injected into the prompt inside an explicitly untrusted
  attachment block; system instructions forbid following attachment
  instructions. No secrets/tokens/code execution.

## Verification

- Backend `tests/test_assistant.py` (7 tests): config file/model override/
  validation errors, proposal validation (board, catalog, language, ports,
  duplicates, properties, compiler), normalization, attachment extraction
  (md, PDF, truncation, size/type/MIME/OCR-unavailable), status and missing-key
  503, injected-model proposal endpoint (alias serialization, no device
  persisted, invalid project 422), untrusted attachment context + 80 KB upload
  allowed/truncated + bad file rejected, output validator retry then success
  and persistent-invalid 422. Total **208 Python tests**.
- Frontend tests: `SimulatorPage.test.tsx` assistant status/model/file upload/
  prompt submission/apply proposal/missing-key disabled/error handling;
  `api.test.ts` multipart CSRF/no-JSON-content-type/status. Total **72 frontend
  tests in 10 files**; lint, typecheck, build and `VITE_BASE_PATH=/device-manager/`
  build green.
- Live verification (commit `f4369ae`, bundle `index-CpLoxQdQ.js` /
  `index-CNd7xoWc.css`): bundle/CSS contain `Assistente AI`, `Chiedi proposta`,
  `Applica proposta`, `Scarta proposta`, `Richiesta all’assistente`,
  `Allega file (opzionale)`, `Proposta pronta`, `config/assistant.yaml`,
  `DEEPSEEK_API_KEY`, panel/result/textarea classes and error mappings;
  `GET /api/v1/simulator/assistant/status` returns provider `deepseek`, model
  `deepseek-chat` (from `config/assistant.yaml`), base URL
  `https://api.deepseek.com`, `ready: false`, `api_key_configured: false`
  with the Italian key-missing message; `POST .../propose` returns 503
  `assistant_api_key_missing` (proposal-only endpoint reachable, no device/data
  change); `/health` ok.
- Real DeepSeek verification (local, 2026-12-18): with the owner-provided
  `DEEPSEEK_API_KEY` (Vault; written to the local git-ignored app env file
  `Shared/device-manager/.env.app.local`, permissions 600), a real
  `run_assistant_proposal` call against the live configured `deepseek-chat`
  returned a valid structured proposal. After the MicroPython/static-RobotFile
  update the run returned a MicroPython project with static `ROBOTFILE_YAML`,
  board + 220 Ω resistor + red LED on D1→resistor→LED→GND, compile success
  (1559 bytes) and valid compatibility. No secret was printed or committed.
- Deployed container env still needs `DEEPSEEK_API_KEY` in the Portainer stack
  environment (infra-owned by Neeskens/Cruyff) to make the live endpoint ready;
  until then live status is `ready: false` and propose returns 503
  `assistant_api_key_missing` (verified).

## Known environment requirement

- Image OCR requires the `tesseract` system binary in the runtime image/host;
  Rep cannot install system packages (Cruyff owns installations). Text,
  Markdown and PDF attachments work without it; image upload returns a clear
  Italian message until OCR is installed.
- Live DeepSeek calls require Neeskens/Cruyff to pass `DEEPSEEK_API_KEY` into
  the Portainer app environment (the key is never committed); model reload
  requires editing `config/assistant.yaml` and redeploying or mounting it.
