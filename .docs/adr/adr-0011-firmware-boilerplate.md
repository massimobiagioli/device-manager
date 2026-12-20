# ADR-0011: Firmware boilerplate download (AI-ready device firmware kit)

- **Date:** 2026-12-18
- **Deciders:** Owner, Rep (Lead Dev), Michels (AI Engineer)

## Status
Accepted; amended by [ADR-0012](adr-0012-single-firmware-project-package.md)
(one package for the boilerplate and the simulator export; template moved to
`templates/firmware-project/`).

## Context
The Firmware catalog page needs a "Download boilerplate" action that gives the
operator a ready-to-flash starting point for a device: the bare-metal C firmware
scaffold plus an AI-ready project harness so that a human or an AI agent can
keep developing the firmware in the same conventions as the platform. The
firmware must be bare-metal C (no Arduino, no C++/MicroPython), the RobotFile
must be a static YAML v1 constant, and the kit must teach the MQTT contract and
hardware compatibility rules.

## Decision
- The boilerplate is a self-contained project template shipped as a ZIP and
  served by the Firmware page. Its contents live under
  `templates/firmware-boilerplate/` in the repository.
- Contents:
  - `AGENTS.md` — the AI/dev operating manual for the firmware project.
  - `.agents/skills/` — skills for the enrollment flow and static RobotFile
    embedding.
  - `.docs/mqtt-topics.md` — the v1 topic and envelope contract.
  - `.docs/bare-metal-c.md` — bare-metal C firmware authoring guide.
  - `.docs/hardware-compatibility.md` — board compatibility guidelines.
  - `Makefile` — `help` is the default target; provides `build`, `flash` and
    `clean`.
- The ZIP is generated from the template with the firmware's hardware code and
  version substituted into the static RobotFile example; it never contains
  secrets or a fixed IP (`magicbox.local` only).

## Alternatives
- **Firmware source only (no harness):** rejected — the owner explicitly wants
  the AI harness (AGENTS.md, skills, docs) included so the project is
  AI-ready.
- **Hardcode the boilerplate in the API handler:** rejected — a template in the
  repository is reviewable, versioned and reused by humans and agents alike.

## Consequences
- Easier: one reviewed, versioned source of truth for the downloadable kit; the
  AI assistant and a human start from the same conventions.
- Requires: a download endpoint on the Firmware page that renders the template
  into a ZIP per firmware; keeping the template in sync when the MQTT contract
  or RobotFile schema changes.
