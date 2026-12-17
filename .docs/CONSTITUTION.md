# Device Manager Constitution

## Purpose

Device Manager is the central server for a fleet of MQTT-connected IoT circuits
("devices": ESP32 or Raspberry Pi Pico boards). Each device describes itself with
a YAML **RobotFile** (hardware, firmware version, channels, commands, monitored
values). On first contact a device **enrolls lazily**; the server registers it,
keeps its state current, dispatches messages through a durable queue, exposes a
small REST API for reading devices and sending commands, and feeds Grafana
dashboards. A **fake-device** application speaks the same protocol so the whole
path can be tested without physical hardware.

This document is the project's non-negotiable foundation. It says why the
project exists and what it will never do.

## Scope

### In scope

- MQTT uplink/downlink between devices and the server, through a queue-based
  dispatch path (enroll, register, heartbeat, channel data, commands).
- Lazy, self-service device registration driven by a valid RobotFile v1.
- Device registry, descriptor versioning, live online/offline state, and
  command tracking (pending/sent/acked/succeeded/failed/timeout).
- A REST API for listing/reading devices and sending declared commands.
- A responsive web frontend (React + TypeScript + Vite) served by FastAPI for
  listing devices, reading state and sending commands.
- Grafana dashboards over PostgreSQL rollups (messages per day/month/year,
  online devices, fleet composition, command health).
- A fake-device test application and its failure scenarios.
- Broker authentication, transport encryption, device token verification,
  payload size limits and safe YAML parsing.

### Out of scope (v1)

- Firmware over-the-air (OTA) updates.
- A device provisioning portal or server-side-rendered UI (the console is a
  client-side SPA served by FastAPI; no SSR).
- Multi-tenant or multi-site separation (single fleet in v1).
- Custom downlink channels beyond commands declared in the RobotFile.
- Long-term raw message analytics beyond the configured retention window.

## Requirements

1. A device becomes known only through a valid `enroll` message carrying a
   unique `hardware_uid` and a valid RobotFile; there is no manual
   pre-creation.
2. Every RobotFile is validated against schema v1 before any device record or
   descriptor version is created; invalid descriptors are rejected with a
   machine-readable error and no side effects.
3. Every device has at most one active descriptor; descriptor history is
   immutable and versioned by content hash.
4. All uplink messages pass through a durable queue with idempotent handlers,
   bounded retries, and a dead-letter queue; no accepted message is silently
   lost.
5. Server receive time is authoritative for state, ordering and rollups; the
   device `sent_at` timestamp is informational only.
6. Commands are validated against the active descriptor at issue time, tracked
   through a monotonic lifecycle, and never silently auto-retried.
7. The API and any future web UI are served at `https://magicbox.local/device-manager`
   through Kong; never a fixed IP.
8. No secrets are committed. Credentials live only in the Ansible vault and
   git-ignored files; apps read them from environment variables. Device tokens
   are stored hashed and never logged.
9. Everything is written in English: code, comments, docs, commit messages.
10. Every significant technical decision is recorded as an ADR in
    `.docs/adr/` and listed in `.docs/adr/registry.md`.
