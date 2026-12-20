---
name: robotfile-static-embed
description: Keep the RobotFile a single static ROBOTFILE_YAML constant in src/robotfile.h, valid YAML v1 and in sync with robotfile.yaml, hardware and firmware version. Use whenever the RobotFile, its channels or the firmware version change.
---

# Static RobotFile embedding

Keep the RobotFile a single static top-level constant in the firmware.

## Rules

- One definition, top-level, `static const char ROBOTFILE_YAML[] = "..."`.
- Valid YAML v1; `hardware` and `firmware_version` exactly match the catalog.
- Never built at runtime, never read from a file/network/env, never split or
  concatenated dynamically.

## Check before considering it done

- Exactly one static `ROBOTFILE_YAML` definition exists in the source.
- It parses as YAML v1 and matches the selected hardware and firmware version.
- No `f`-string-style runtime assembly or dynamic parts.
