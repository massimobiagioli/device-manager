# Toolchains per board

`make doctor HW=<board>` tells you what is missing. `make flash` runs it first.

| HW | Compiler (`CC`) | Flasher | Notes |
|---|---|---|---|
| `MOCK` | any host C compiler (`cc`, gcc or clang) | none | Virtual test-lab board: `make flash HW=MOCK` builds, `make run HW=MOCK` runs it here. |
| `ESP8266` | `xtensa-lx106-elf-gcc` | `esptool` (`python3 -m esptool`) | Serial port with `PORT=/dev/ttyUSB0` (macOS `/dev/cu.usbserial-*`, Windows `COM3`). |
| `RPI_PICO` | `arm-none-eabi-gcc` | `picotool` | Hold BOOTSEL while plugging in the board. |

## Status of physical boards

`src/bsp.c` ships a full host implementation for `MOCK` and **no-op stubs** for
physical boards. A physical board builds and flashes only after:

1. the board SDK startup code and linker script are added to the build, and
2. every BSP function in `src/bsp.c` is bound to the board SDK (GPIO, timer,
   watchdog, UART, Wi-Fi/TLS MQTT to `magicbox.local:8883`).

Until then a physical flash would not run the application. Real hardware is
also subject to the platform's production gate; use `HW=MOCK` in the test lab.

## Overrides

Every tool is a Make variable: `make flash CC=/opt/xtensa/bin/xtensa-lx106-elf-gcc ESPTOOL=esptool.py PORT=/dev/ttyUSB1`.
