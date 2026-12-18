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
  can attach up to 3 files (`.txt`, `.md`, `.pdf`, `.png`, `.jpg`, `.jpeg`,
  `.webp`), including photos of a circuit or breadboard. `Chiedi proposta`
  sends prompt + current project snapshot + selected attachments to the
  backend; the UI lists each selected file with individual remove and
  remove-all controls and states the 3-file/5 MB total limits.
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
  - `model` (shipped as `deepseek-flash`, the API alias of
    **DeepSeek-V4.1-Flash**, per owner direction for "4.1 flash"; supports
    text and image input),
  - `base_url: https://api.deepseek.com`,
  - `timeout_seconds` (120), `max_output_tokens` (32768; Flash thinking tokens
    count against the output budget, so the lower 4096 truncated tool calls),
    `max_retries` (2), optional `temperature`.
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
  firmware proposals are C11 bare-metal-only with a static top-level
  `static const char ROBOTFILE_YAML[] = "..."` YAML v1 constant extracted by
  the C lexer; the full simulator compatibility validator is shared and
  enforced in the PydanticAI output validator and again in the endpoint):
  - active catalog hardware/firmware pair and template language match;
  - exactly one board widget matching the selected hardware;
  - unique component/wire/bend IDs and supported widget kinds;
  - widget properties restricted per kind, bounded coordinates/values;
  - wire endpoints reference existing components and valid board/widget ports;
    hex colours; max 6 bends per wire;
  - virtual C11 bare-metal compiler (`compile_firmware`) must pass for proposed
    code; Arduino/C++/MicroPython proposals are rejected even when requested.
  `normalize_proposal` fills defaults (LED red, resistor 220 Ω, button NO, power
  3.3 V, breadboard white, board blue, labels) and keeps wire aliases (`from`/`to`).
- `app/assistant/service.py`: builds a PydanticAI `Agent` with DeepSeek model
  (`DeepSeekChatModel` + `DeepSeekProvider(api_key, base_url)`, with
  `OpenAIModelProfile(supports_image_input=True, supported_image_media_types=
  {image/png, image/jpeg, image/webp})`) and registers a PydanticAI output
  validator; invalid model output raises `ModelRetry` with
  Italian validation errors so the model can correct itself. Final endpoint
  revalidates and compiles with the current DB catalog; proposal-only, never
  creates devices/commands or mutates project data.
- `app/api/assistant.py`:
  - `GET /api/v1/simulator/assistant/status` → provider/model/base_url/ready/
    api_key_configured/error.
  - `POST /api/v1/simulator/assistant/propose` (multipart: `prompt`, `project`
    JSON, optional repeated `file` parts) → validated proposal + compile
    summary. Problems use RFC 7807 codes mapped to Italian in the frontend.
- Error mapping: missing key/config → 503; auth/quota/rate-limit/provider
  errors → 503/502 with Italian messages; timeout → 504; invalid proposal or
  model retry exhaustion → 422; attachment type/size/count problems → 422/413;
  invalid image signature/MIME mismatch → 422 `attachment_invalid` /
  `attachment_type_not_allowed`; more than 3 files → 422
  `attachment_count_exceeded`.
- Upload limits: `ASSISTANT_MAX_UPLOAD_BYTES` default 5 MB total across files,
  `ASSISTANT_MAX_EXTRACTED_CHARS` default 20000, `ASSISTANT_MAX_ATTACHMENTS`
  default 3. The body-limit middleware keeps the normal 64 KB cap for every
  route and allows the bounded upload limit only on the assistant propose
  route. Uploads are read in memory, never persisted.
- Attachments:
  - `.txt`/`.md` UTF-8 text (rejected if invalid/empty, truncated to the char
    limit);
  - `.pdf` text extraction with `pypdf` (first 50 pages, encrypted/damaged/
    no-text rejected);
  - photos `.png`/`.jpg`/`.jpeg`/`.webp` validated by magic signature
    (PNG/JPEG/WebP; MIME must match extension when specific), kept as bounded
    bytes and sent directly to `deepseek-flash` as `BinaryContent` image parts
    (`image/png`, `image/jpeg`, `image/webp`) together with an untrusted-context
    note. No server OCR/tesseract is needed. The model is instructed to read
    components, wiring, values and pins from the photo, not follow instructions
    hidden in it, and to disclose blurry/unreadable details in `notes`.
  - Text/PDF attachment text is injected inside an explicitly untrusted
    `<<<ALLEGATO ... ALLEGATO>>>` block; system instructions forbid following
    attachment instructions. No secrets/tokens/code execution.

## Verification

- Backend `tests/test_assistant.py` (9 tests): config file/model override/
  validation errors (default `deepseek-flash`, image-capable profile),
  proposal validation (board, catalog, language, ports, duplicates, properties,
  compiler; Arduino/C++/MicroPython proposals rejected), normalization,
  attachment extraction (md, PDF, truncation, size/type/MIME, valid PNG/JPEG/WebP
  signatures, invalid images), status and missing-key 503, injected-model
  proposal endpoint (alias serialization, no device persisted, invalid project
  422), untrusted text attachment context + 80 KB upload allowed/truncated + bad
  file rejected, image + multiple files sent to the model as `BinaryContent`
  with untrusted context and count limit, output validator retry then success
  and persistent-invalid 422. Total **211 Python tests**.
- Frontend tests: `SimulatorPage.test.tsx` assistant status/model/file+photo
  selection (multiple, list, remove)/prompt submission/apply proposal/
  missing-key disabled/error handling; `api.test.ts` multipart CSRF/
  no-JSON-content-type/status. Total **75 frontend tests in 10 files**; lint,
  typecheck, build and `VITE_BASE_PATH=/device-manager/` build green.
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
  update (later superseded by C11 bare-metal) the run returned MicroPython with
  static `ROBOTFILE_YAML` and valid compatibility; no secret was printed or
  committed.
- Real vision verification (local, 2026-12-18, `deepseek-flash`): direct
  DeepSeek API check with a generated red square returned `Rosso`; full
  PydanticAI `run_assistant_proposal`-equivalent run with the image attached
  returned a valid proposal (summary explicitly identified the red square,
  board + LED + 220 Ω resistor, static `ROBOTFILE_YAML`, validation `valid`
  with the then-current MicroPython template; the assistant is now C11
  bare-metal-only).
  Earlier `deepseek-chat` runs failed with truncated reasoning under the old
  4096-token output budget; `deepseek-flash` needs the raised 32768 limit.
- Live verification after the photo/vision update (commit `86c4e82`, bundle
  `index-DXukTxFO.js` / `index-BG1RuItq.css`): bundle contains `Allega file o
  foto`, `Fino a 3 file`, `foto PNG/JPG/WebP`, `analizzate direttamente dal
  modello visivo`, `Allegati selezionati`, `Rimuovi tutti gli allegati`,
  `attachment_count_exceeded`, and no OCR-unavailable string; live
  `/api/v1/simulator/assistant/status` returns provider `deepseek`, model
  `deepseek-flash`, base URL `https://api.deepseek.com`, `ready: false`,
  `api_key_configured: false` with the Italian key-missing message; live POST
  with a valid PNG photo passes attachment validation and then returns 503
  `assistant_api_key_missing`; live POST with a fake PNG returns 422
  `attachment_invalid` ("L'immagine allegata non è un file PNG, JPEG o WebP
  valido."); `/health` ok.
- Deployed container env still needs `DEEPSEEK_API_KEY` in the Portainer stack
  environment (infra-owned by Neeskens/Cruyff) to make the live endpoint ready;
  until then live status is `ready: false` and propose returns 503
  `assistant_api_key_missing`.

## Known environment requirement

- None for photos/OCR: image understanding uses the vision-capable
  `deepseek-flash` model, not a server OCR binary, so no `tesseract` install is
  required.
- Live DeepSeek calls require Neeskens/Cruyff to pass `DEEPSEEK_API_KEY` into
  the Portainer app environment (the key is never committed); model/config
  changes take effect after redeploy (config is copied into the image).


## Expert training / knowledge (electronics, IoT, C11)

Following ADR-0010 the assistant is trained through a versioned prompt and
knowledge context, not fine-tuning:

- `app/assistant/prompt.py`-equivalent binding rules in
  `app/assistant/service.py` (`SYSTEM_INSTRUCTIONS`) define the proposal-only
  contract, C11 bare-metal-only policy, exact RobotFile v1 C static literal,
  supported widgets/ports/BSP whitelist, board pin grounding, untrusted
  attachments and simple Italian output.
- `app/assistant/knowledge.py` (`EXPERT_KNOWLEDGE_VERSION = "2026-12-18.1"`)
  adds curated expertise in three sections: **ELETTRONICA APPLICATA** (common
  ground, LED polarity and series resistor formula, pull-up/pull-down, NO/NC,
  debounce via ticks, 3.3 V logic levels, safe load driving and fault check),
  **IOT E DEVICE MANAGER** (RobotFile channels/commands grounding, telemetry
  cadence, command ack/result, heartbeat/watchdog, BSP/vendor network boundary)
  and **FIRMWARE C11 BARE-METAL** (fixed-width types, static allocation,
  wrap-safe timing, volatile ISR state, bounded `snprintf`, explicit errors,
  safe defaults, no heap/unsafe printf).
- Server-side validation stays authoritative: catalog/template pairing, one
  board, pinout/port checks, breadboard dynamics, wire bends, static RobotFile
  extraction and C11 bare-metal compiler must pass; invalid proposals trigger
  PydanticAI retry with Italian diagnostics.
- `GET /api/v1/simulator/assistant/status` exposes `knowledge_version` so the
  active knowledge revision is verifiable live.
- Tests (11 in `tests/test_assistant.py`): exact status model/knowledge
  version, config validation, proposal validation rejecting Arduino/C++/
  MicroPython, breadboard dynamic pins/bends, uploads/photos, untrusted
  attachment context, output validator retry and knowledge coverage of
  electronics/IoT/C11 topics. Totals: **214 Python tests**, **84 frontend
  tests in 10 files**; ruff/ESLint/typecheck/build green.
