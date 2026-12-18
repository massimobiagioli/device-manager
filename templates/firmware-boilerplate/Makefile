# Device firmware — bare-metal C11 build and flash harness.
# ESP8266 flashing uses Espressif esptool (esptool.py or python3 -m esptool).
# `make` and `make help` show this help; help is the default target.
# Board files live in src/, include/ and src/robotfile.h is pre-generated for
# {{HARDWARE_CODE}} firmware {{FIRMWARE_CODE}} version {{FIRMWARE_VERSION}}.

HW      ?= {{HARDWARE_CODE}}
PORT    ?= /dev/ttyUSB0
BAUD    ?= 115200
BUILD_DIR := out
SRCS    := $(wildcard src/*.c)
OBJS    := $(patsubst src/%.c,$(BUILD_DIR)/%.o,$(SRCS))
ELF     := $(BUILD_DIR)/firmware.elf
CFLAGS  ?= -std=c11 -Os -Wall -Wextra -Werror -Isrc -Iinclude
LDFLAGS ?=

ifeq ($(HW),ESP8266)
  ifeq ($(origin CC),default)
    CC := xtensa-lx106-elf-gcc
  endif
  OBJCOPY ?= xtensa-lx106-elf-objcopy
  ESPTOOL ?= python3 -m esptool
  BIN     := $(BUILD_DIR)/firmware.bin
  FLASH_CMD = $(ESPTOOL) --chip esp8266 --port $(PORT) --baud $(BAUD) write_flash 0x0 $(BIN)
else ifeq ($(HW),RPI_PICO)
  ifeq ($(origin CC),default)
    CC := arm-none-eabi-gcc
  endif
  OBJCOPY ?= arm-none-eabi-objcopy
  ELF2UF2 ?= elf2uf2
  PICOTOOL ?= picotool
  BIN     := $(BUILD_DIR)/firmware.uf2
  FLASH_CMD = $(PICOTOOL) load -f $(ELF) && $(PICOTOOL) reboot
else ifeq ($(HW),MOCK)
  ifeq ($(origin CC),default)
    CC := cc
  endif
  BIN     := $(BUILD_DIR)/firmware
  FLASH_CMD = echo "MOCK virtual test-lab board ready: $(BIN) (no physical flash needed)"
else
  ifeq ($(origin CC),default)
    CC := cc
  endif
  BIN     := $(BUILD_DIR)/firmware
  FLASH_CMD = echo "No physical flasher configured for HW=$(HW); override CC/FLASH_CMD"
endif

CPPFLAGS := -DBOARD_$(subst -,_,$(HW))

.DEFAULT_GOAL := help

.PHONY: help build flash clean

help: ## Show this help (default target)
	@echo "Device firmware for Device Manager (bare-metal C11)"
	@echo "Firmware {{FIRMWARE_CODE}} · {{HARDWARE_CODE}} · {{FIRMWARE_VERSION}}"
	@echo ""
	@echo "Usage: make [target] [HW=$(HW)] [PORT=$(PORT)] [BAUD=$(BAUD)]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*## "}; {printf "  %-8s %s\n", $$1, $$2}'
	@echo ""
	@echo "Supported HW values: ESP8266, RPI_PICO, MOCK"
	@echo "Current: HW=$(HW) CC=$(CC) PORT=$(PORT) BAUD=$(BAUD)"

$(BUILD_DIR):
	@mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/%.o: src/%.c | $(BUILD_DIR)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

$(ELF): $(OBJS)
	$(CC) $(OBJS) $(LDFLAGS) -o $@

ifeq ($(HW),ESP8266)
$(BIN): $(ELF)
	$(OBJCOPY) -O binary $< $@
else ifeq ($(HW),RPI_PICO)
$(BIN): $(ELF)
	$(ELF2UF2) $< $@
else
$(BIN): $(ELF)
	cp $(ELF) $@
endif

build: $(BIN) ## Compile the bare-metal C11 firmware for HW
	@echo "Built $(BIN) for HW=$(HW)"

flash: build ## Build and flash the firmware to the connected device
	$(FLASH_CMD)

clean: ## Remove build artifacts
	rm -rf $(BUILD_DIR)
