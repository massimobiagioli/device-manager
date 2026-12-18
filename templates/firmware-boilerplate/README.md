# Device Manager firmware boilerplate

Bare-metal C11 starter project for **{{HARDWARE_CODE}}** firmware **{{FIRMWARE_CODE}}** version
**{{FIRMWARE_VERSION}}**.

## Quick start

```sh
make            # default target: help
make build HW={{HARDWARE_CODE}}
make flash HW={{HARDWARE_CODE}} PORT=/dev/ttyUSB0
```

For the virtual test-lab board use `HW=MOCK` (`make build` / `make flash HW=MOCK`).
The static RobotFile is already generated in `src/robotfile.h`; see `AGENTS.md`,
`.docs/` and `.agents/skills/` for the full contract and AI harness.
