/* Board Support Package for firmware {{FIRMWARE_CODE}} ({{HARDWARE_CODE}} {{FIRMWARE_VERSION}}).
 *
 * Implements exactly the contract in include/bsp.h, the same read-only bsp.h
 * shown by the Device Manager circuit simulator, so src/main.c compiles
 * unchanged here and in the simulator.
 *
 * - BOARD_MOCK: host implementation for the virtual test-lab board. GPIO is
 *   kept in memory, time is real (monotonic clock) and MQTT traffic is printed
 *   on stdout instead of being sent.
 * - Physical boards (BOARD_ESP8266, BOARD_RPI_PICO, ...): bind each function to
 *   the board SDK/vendor ROM (GPIO registers, timer, Wi-Fi/TLS MQTT client).
 *   Until then these are safe no-op stubs so the project always compiles.
 */
#if defined(BOARD_MOCK)
#define _POSIX_C_SOURCE 199309L
#endif

#include "bsp.h"

#if defined(BOARD_MOCK)
#include <stdio.h>
#include <string.h>
#include <time.h>

#define BSP_MOCK_PINS 64u

static bsp_gpio_level_t g_levels[BSP_MOCK_PINS];
static bool g_configured[BSP_MOCK_PINS];

void bsp_init(void) {
    memset(g_levels, 0, sizeof(g_levels));
    memset(g_configured, 0, sizeof(g_configured));
    setvbuf(stdout, NULL, _IOLBF, 0); /* live output in the VS Code terminal */
    printf("[bsp] virtual board ready ({{HARDWARE_CODE}}, firmware {{FIRMWARE_CODE}} {{FIRMWARE_VERSION}})\n");
    fflush(stdout);
}

void bsp_gpio_init(uint8_t pin, bsp_gpio_mode_t mode) {
    if (pin < BSP_MOCK_PINS) {
        g_configured[pin] = true;
        printf("[gpio] pin %u configured as %s\n", (unsigned)pin,
               mode == BSP_GPIO_MODE_OUTPUT ? "output" : "input");
    }
}

void bsp_gpio_write(uint8_t pin, bsp_gpio_level_t level) {
    if (pin < BSP_MOCK_PINS && g_levels[pin] != level) {
        g_levels[pin] = level;
        printf("[gpio] pin %u -> %s\n", (unsigned)pin, level == BSP_GPIO_HIGH ? "HIGH" : "LOW");
        fflush(stdout);
    }
}

bsp_gpio_level_t bsp_gpio_read(uint8_t pin) {
    if (pin < BSP_MOCK_PINS && g_configured[pin]) {
        return g_levels[pin];
    }
    return BSP_GPIO_LOW;
}

void bsp_gpio_toggle(uint8_t pin) {
    bsp_gpio_write(pin, bsp_gpio_read(pin) == BSP_GPIO_LOW ? BSP_GPIO_HIGH : BSP_GPIO_LOW);
}

uint32_t bsp_timer_ticks(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) {
        return 0u;
    }
    return (uint32_t)((uint64_t)now.tv_sec * 1000u + (uint64_t)now.tv_nsec / 1000000u);
}

void bsp_timer_delay_ms(uint32_t milliseconds) {
    struct timespec pause;
    pause.tv_sec = (time_t)(milliseconds / 1000u);
    pause.tv_nsec = (long)(milliseconds % 1000u) * 1000000L;
    (void)nanosleep(&pause, NULL);
}

void bsp_watchdog_kick(void) {
    /* The host build has no hardware watchdog. */
}

void bsp_uart_write(const char *text) {
    if (text != NULL) {
        fputs(text, stdout);
        fflush(stdout);
    }
}

bool bsp_transport_poll_command(char *command, size_t capacity) {
    /* No broker connection on the host: no downlink commands arrive. */
    if (command != NULL && capacity > 0u) {
        command[0] = '\0';
    }
    return false;
}

void bsp_transport_command_ack(const char *command, bool accepted) {
    printf("[mqtt] command-ack command=%s accepted=%s\n", command ? command : "",
           accepted ? "true" : "false");
    fflush(stdout);
}

void bsp_transport_command_result(const char *command, bool succeeded) {
    printf("[mqtt] command-result command=%s status=%s\n", command ? command : "",
           succeeded ? "succeeded" : "failed");
    fflush(stdout);
}

void bsp_telemetry_send(const char *channel, int32_t temperature_tenths, bool relay_on) {
    printf("[mqtt] channel=%s temperature_tenths=%ld relay_on=%s\n", channel ? channel : "",
           (long)temperature_tenths, relay_on ? "true" : "false");
    fflush(stdout);
}

#else /* Physical board: bind to the board SDK. */

void bsp_init(void) {}

void bsp_gpio_init(uint8_t pin, bsp_gpio_mode_t mode) {
    (void)pin;
    (void)mode;
}

void bsp_gpio_write(uint8_t pin, bsp_gpio_level_t level) {
    (void)pin;
    (void)level;
}

bsp_gpio_level_t bsp_gpio_read(uint8_t pin) {
    (void)pin;
    return BSP_GPIO_LOW;
}

void bsp_gpio_toggle(uint8_t pin) {
    bsp_gpio_write(pin, bsp_gpio_read(pin) == BSP_GPIO_LOW ? BSP_GPIO_HIGH : BSP_GPIO_LOW);
}

uint32_t bsp_timer_ticks(void) {
    return 0u;
}

void bsp_timer_delay_ms(uint32_t milliseconds) {
    (void)milliseconds;
}

void bsp_watchdog_kick(void) {}

void bsp_uart_write(const char *text) {
    (void)text;
}

bool bsp_transport_poll_command(char *command, size_t capacity) {
    (void)command;
    (void)capacity;
    return false;
}

void bsp_transport_command_ack(const char *command, bool accepted) {
    (void)command;
    (void)accepted;
}

void bsp_transport_command_result(const char *command, bool succeeded) {
    (void)command;
    (void)succeeded;
}

void bsp_telemetry_send(const char *channel, int32_t temperature_tenths, bool relay_on) {
    (void)channel;
    (void)temperature_tenths;
    (void)relay_on;
}

#endif
