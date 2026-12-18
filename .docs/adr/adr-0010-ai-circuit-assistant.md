# ADR-0010: Embedded AI circuit assistant (PydanticAI + DeepSeek)

- **Date:** 2026-12-18
- **Deciders:** Owner, Krol (analyst), Rep (Lead Dev), Michels (AI Engineer)

## Status
Accepted

## Context
The operator wants an assistant embedded in Device Manager: describe the
circuit and/or the changes in a prompt, and the agent produces/refines the
circuit, C bare-metal firmware and static RobotFile for the simulator. Only
DeepSeek is used as the LLM provider for now; the model id must be settable in
a dedicated config file, and the API key must live in `.env` (git-ignored, never
committed). The assistant must also accept file uploads alongside the prompt:
plain text (`.txt`), Markdown (`.md`), PDF, and photos of circuits, datasheets
or notes.

## Decision
- Use **PydanticAI** as the agent framework (typed, FastAPI-friendly, structured
  output and tool calls; runs inside the existing Python service).
- Use **DeepSeek** as the only provider for now, through its OpenAI-compatible
  endpoint. The base URL and model id are read from `config/assistant.yaml`,
  never hardcoded. The shipped model is `deepseek-flash` (DeepSeek-V4.1-Flash,
  text+image input) per the owner's "4.1 flash" direction; `timeout_seconds=120`,
  `max_output_tokens=32768`, `max_retries=2`.
- "Train" the agent through its system prompt and tool/validation context, not
  by fine-tuning (DeepSeek is consumed via API). The system prompt frames it as
  an expert in **electronics** (component choice, values, polarity, wiring,
  safety), **IoT** (device/cloud messaging, RobotFile, telemetry, commands) and
  **C11 bare-metal firmware** (no Arduino, no C++, no MicroPython, per the
  owner's binding decision). The prompt requires grounding every claim in the
  catalog pinouts, RobotFile v1 schema and the documented minimal BSP API, and
  forbids inventing pins, part numbers, APIs or frameworks.
- Read the DeepSeek API key from the environment (`DEEPSEEK_API_KEY` in the
  git-ignored `.env`), never from committed code. It is requested from the owner
  when the assistant first needs to run.
- Treat the assistant output (circuit, firmware, RobotFile) as a proposal: it
  must be validated against the catalog hardware/firmware compatibility rules,
  the C11 bare-metal subset and the RobotFile v1 schema, and reviewed by a human
  before use. No hallucinated pins, APIs or part numbers.
- Accept up to 3 uploads (5 MB total) together with the prompt. Text and Markdown
  are read into the prompt context verbatim (bounded length); PDF text is
  extracted server-side with `pypdf` (first 50 pages) before being passed to the
  model; photos (`png`, `jpg`, `jpeg`, `webp`) are validated by signature and
  sent directly to the vision-capable `deepseek-flash` model as image content
  parts with an untrusted-data note (no server OCR/tesseract dependency).
  Allowed extensions and MIME types are a fixed allowlist; other types are
  rejected with a clear message.
- Cap uploads and extracted content by size/count (configurable, with sane
  defaults) and never persist uploads or extracted text beyond the in-flight
  request unless the user explicitly saves them; uploaded content is untrusted
  input and must never override the assistant's system instructions.

## Alternatives
- **Raw OpenAI SDK / direct HTTP calls:** rejected — PydanticAI gives typed
  tools, structured output and validation with less hand-rolled glue.
- **Other providers (OpenAI, Anthropic) or a multi-provider router:** rejected
  for now — DeepSeek only, per the owner; PydanticAI's provider abstraction
  keeps adding providers later cheap.
- **Server OCR for images:** rejected — DeepSeek-V4.1-Flash accepts images
  directly and understands circuit photos without an extra tesseract install.
- **LangChain / LlamaIndex:** rejected — heavier than this task needs;
  PydanticAI is enough and integrates directly with FastAPI.

## Consequences
- Easier: one typed agent in the existing service; model and provider are
  configurable; the key stays out of the repository; photos need no system OCR.
- Requires: pinning `pydantic-ai` (and the DeepSeek/OpenAI-compatible client) in
  `pyproject.toml`/`uv.lock`; a config file for the model; `DEEPSEEK_API_KEY` in
  `.env`; human review plus catalog/C11/RobotFile validation of every assistant
  output (No AI-Slop).
- Adds upload handling to the same service: strict file-type allowlist, size
  and count caps, PDF text extraction, signature-checked images passed to the
  vision model, and the existing security posture (validate before store/queue,
  no secrets, no execution of uploaded content).
- The firmware language is strictly C11 bare-metal; Arduino/C++/MicroPython
  proposals are rejected by schema/validator even when explicitly requested, and
  the assistant explains the conversion and BSP/radio boundary.

## Expert knowledge (versioned, not fine-tuned)
- `app/assistant/knowledge.py` carries the versioned expert knowledge
  (`EXPERT_KNOWLEDGE_VERSION = "2026-12-18.1"`) injected after the binding
  system rules: applied electronics (common ground, LED polarity and series
  resistor sizing, pull-up/pull-down, NO/NC, debounce, logic levels, load
  drivers, safe power-up diagnosis), IoT/Device Manager (RobotFile v1
  channels/commands, telemetry cadence, command ack/result, heartbeat/watchdog,
  vendor/BSP network boundary) and embedded C11 bare-metal (fixed-width types,
  static memory, wrap-safe `bsp_timer_ticks()` timing, volatile ISR state,
  bounded `snprintf`, explicit errors and safe defaults).
- The model stays grounded in the live catalog, board pinouts, RobotFile v1
  schema, documented BSP subset and server-side C11 compatibility validation;
  it never invents pins, components or APIs. The knowledge is versioned in git
  and exposed by `GET /api/v1/simulator/assistant/status` as
  `knowledge_version`.
