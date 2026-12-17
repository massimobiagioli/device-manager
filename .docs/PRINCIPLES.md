# Device Manager Engineering Principles

One principle per section, each with what it means in this project.

## Lean

Build the smallest thing that delivers value; remove waste; decide at the last
responsible moment.

- What it means here: ship the smallest increments in the analysis delivery
  plan (registry/enrollment → channels/commands → dashboards → hardening).
  Defer OTA, UI and custom downlink channels explicitly (non-goals).
- Defer decisions that have a safe default: the MQTT broker choice is decided by
  a time-boxed spike (Neeskens) rather than guessed up front.

## Agile

Short iterations, working software over docs, inspect and adapt.

- What it means here: each increment has exit criteria and is demonstrable end
  to end through the fake-device. The Jenkins pipeline lints and tests every
  branch and deploys `main` automatically; a push is live within minutes.

## XP (Extreme Programming)

Pair where it helps, small releases, refactor mercilessly, collective ownership.

- What it means here: small, reviewable commits; the modular monolith is split
  along clear module boundaries (`descriptor`, `registry`, `state`, `channels`,
  `commands`, `stats`, `api`) so refactoring stays cheap. No single owner of a
  module.

## DDD (Domain-Driven Design)

Model the domain in a ubiquitous language; keep domain logic at the core.

- What it means here: speak the domain words — Device, RobotFile, descriptor
  version, channel, enrollment, command lifecycle — in code, docs and the API.
  The domain model (section 6 of the analysis) is the source of truth; the
  RobotFile is an explicit, versioned contract, not an afterthought.

## TDD (Test-Driven Development)

Write a failing test first, then the minimum code to pass, then refactor.

- What it means here: unit-test the descriptor parser/validator and the command
  state machine; integration-test every flow through the fake-device scenarios.
  CI runs `pytest` on every branch; no feature lands without its test.

## Security-First

Threat-model before building; never commit secrets; least privilege; validate
every input.

- What it means here: MQTT over TLS where devices support it, broker ACLs that
  restrict a device to its own topics, a fleet enrollment credential plus
  per-device tokens, safe YAML loading, strict schemas, payload size limits and
  per-device rate limits. Inputs are validated before they touch the store or
  the queue. Secrets never leave the vault and git-ignored files.

## No AI-Slop

AI helps, it does not decide. Every AI-generated line is reviewed, understood,
tested and justified; no boilerplate noise, no hallucinated APIs, no
copy-paste without ownership.

- What it means here: generated code is reviewed by a human (Rep and devs),
  pinned in `uv.lock`, linted with `ruff`, and covered by tests. No invented
  versions or APIs: every pinned dependency below is the real one from the repo
  or the MagicBox infra.
