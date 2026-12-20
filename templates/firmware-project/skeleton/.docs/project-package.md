# Firmware project package

One package, two entry points. Both produce exactly the same layout, built by
the same server-side generator:

| Where | Button | Content of `src/main.c`, `src/robotfile.h`, `include/broker_config.h`, `README.md`, `project.json` |
|---|---|---|
| Firmware catalog | Scarica Boilerplate | Defaults of a new simulator project for `{{HARDWARE_CODE}}` `{{FIRMWARE_VERSION}}` (empty circuit) |
| Circuit simulator | Esporta progetto | The project as edited in the simulator (code, RobotFile, circuit) |

Everything else (`AGENTS.md`, `.docs/`, `.agents/`, `.vscode/`, `Makefile`,
`include/bsp.h`, `src/bsp.c`) is the shared harness and is identical.

## Files you edit

- `src/main.c` — the application.
- `robotfile.yaml` — the RobotFile. The simulator regenerates `src/robotfile.h`
  from it on import. If you build locally after editing it, update the
  `ROBOTFILE_YAML` literal in `src/robotfile.h` too (or re-import and export).
- `include/broker_config.h`, `README.md`.

## Files you do not edit

- `include/bsp.h` — the BSP contract; the simulator normalizes it on import.
- `project.json` — written by the platform; it carries the circuit.

## Round-trip with the simulator

1. Esporta progetto (or Scarica Boilerplate) → unzip → open the folder in VS Code.
2. Edit, then `make build HW=MOCK` / `make run HW=MOCK` to check it.
3. Zip the folder (or just `project.json` plus the edited files) and use
   **Importa progetto** in the simulator. A boilerplate has an empty circuit:
   importing it keeps the code and RobotFile and leaves only the board.
