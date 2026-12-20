# Device Manager firmware project: bare-metal C11 build and flash.
# Firmware {{FIRMWARE_CODE}} for {{HARDWARE_CODE}}, version {{FIRMWARE_VERSION}}.
#
# The same package comes from "Scarica Boilerplate" (Firmware catalog) and from
# "Esporta progetto" (circuit simulator). `make` alone shows the help.
#
#   make flash              build and flash for HW={{HARDWARE_CODE}}
#   make flash HW=MOCK      virtual test-lab board, no hardware or toolchain needed
#   make run HW=MOCK        run the firmware on this computer (Ctrl+C to stop)

HW        ?= {{HARDWARE_CODE}}
PORT      ?= /dev/ttyUSB0
BAUD      ?= 115200
BUILD_DIR ?= out/$(HW)
SRCS      := $(wildcard src/*.c)
OBJS      := $(patsubst src/%.c,$(BUILD_DIR)/%.o,$(SRCS))
ELF       := $(BUILD_DIR)/firmware.elf

# Header-level `static const` contract values (ROBOTFILE_YAML, broker config)
# are intentionally unused in some translation units.
CFLAGS    ?= -std=c11 -Os -Wall -Wextra -Wno-unused-const-variable
CPPFLAGS  := -Isrc -Iinclude -DBOARD_$(subst -,_,$(HW))
LDFLAGS   ?=

ifeq ($(HW),ESP8266)
  ifeq ($(origin CC),default)
    CC := xtensa-lx106-elf-gcc
  endif
  OBJCOPY ?= xtensa-lx106-elf-objcopy
  ESPTOOL ?= python3 -m esptool
  BIN     := $(BUILD_DIR)/firmware.bin
  FLASHER := $(firstword $(ESPTOOL))
  FLASH_CMD = $(ESPTOOL) --chip esp8266 --port $(PORT) --baud $(BAUD) write_flash 0x0 $(BIN)
else ifeq ($(HW),RPI_PICO)
  ifeq ($(origin CC),default)
    CC := arm-none-eabi-gcc
  endif
  OBJCOPY ?= arm-none-eabi-objcopy
  PICOTOOL ?= picotool
  BIN     := $(BUILD_DIR)/firmware.elf
  FLASHER := $(PICOTOOL)
  FLASH_CMD = $(PICOTOOL) load -f $(ELF) && $(PICOTOOL) reboot
else ifeq ($(HW),MOCK)
  ifeq ($(origin CC),default)
    CC := cc
  endif
  BIN     := $(BUILD_DIR)/firmware
  FLASHER :=
  FLASH_CMD = @echo "Virtual board ready: $(BIN). Nothing to write on hardware; use 'make run HW=MOCK' to start it."
else
  ifeq ($(origin CC),default)
    CC := cc
  endif
  BIN     := $(BUILD_DIR)/firmware
  FLASHER :=
  FLASH_CMD = @echo "No flasher configured for HW=$(HW): set FLASH_CMD for your board."
endif

.DEFAULT_GOAL := help

.PHONY: help doctor build flash run clean

help: ## Show this help (default target)
	@echo "Device Manager firmware {{FIRMWARE_CODE}} · {{HARDWARE_CODE}} · {{FIRMWARE_VERSION}} (bare-metal C11)"
	@echo ""
	@echo "Usage: make <target> [HW=$(HW)] [PORT=$(PORT)] [BAUD=$(BAUD)]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  %-8s %s\n", $$1, $$2}'
	@echo ""
	@echo "Boards: ESP8266, RPI_PICO, MOCK (virtual test-lab board, runs on this computer)"
	@echo "Current: HW=$(HW) CC=$(CC) PORT=$(PORT)"

doctor: ## Check that the compiler and flasher for HW are installed
	@command -v $(firstword $(CC)) >/dev/null 2>&1 || { \
		echo "Missing compiler '$(CC)' for HW=$(HW)."; \
		echo "Install the $(HW) toolchain (see .docs/toolchains.md) or try the virtual board: make flash HW=MOCK"; \
		exit 1; }
	@if [ -n "$(FLASHER)" ]; then \
		command -v $(FLASHER) >/dev/null 2>&1 || { \
			echo "Missing flasher '$(FLASHER)' for HW=$(HW)."; \
			echo "Install it (see .docs/toolchains.md) or try the virtual board: make flash HW=MOCK"; \
			exit 1; }; \
	fi
	@echo "OK: toolchain for HW=$(HW) found ($(CC))."

$(BUILD_DIR):
	@mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/%.o: src/%.c $(wildcard src/*.h include/*.h) | $(BUILD_DIR)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

$(ELF): $(OBJS)
	$(CC) $(OBJS) $(LDFLAGS) -o $@

ifeq ($(HW),ESP8266)
$(BIN): $(ELF)
	$(OBJCOPY) -O binary $< $@
else ifneq ($(BIN),$(ELF))
$(BIN): $(ELF)
	cp $(ELF) $@
endif

build: doctor $(BIN) ## Compile the firmware for HW
	@echo "Built $(BIN) for HW=$(HW)"

flash: build ## Build and flash the firmware to the connected board (HW, PORT)
	$(FLASH_CMD)

run: ## Build and run the firmware on this computer (HW=MOCK only)
ifeq ($(HW),MOCK)
	@$(MAKE) --no-print-directory build HW=MOCK
	./$(BIN)
else
	@echo "'make run' needs the virtual board: make run HW=MOCK"
	@exit 1
endif

clean: ## Remove build artifacts
	rm -rf out
