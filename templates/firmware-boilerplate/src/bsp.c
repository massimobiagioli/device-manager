/* Portable Board Support Package reference implementation.
 * BOARD_MOCK runs on the host for the test-lab/simulator; for real ESP8266 or
 * RPI_PICO hardware bind these calls to the board SDK/vendor transport.
 */
#include "bsp.h"
#include "firmware_config.h"

#include <stdio.h>
#include <string.h>
#include <time.h>

#if defined(BOARD_MOCK)
static int g_gpio_levels[64];
static bool g_gpio_configured[64];
#endif

void bsp_init(void) {
#if defined(BOARD_MOCK)
    memset(g_gpio_levels, 0, sizeof(g_gpio_levels));
    memset(g_gpio_configured, 0, sizeof(g_gpio_configured));
    printf("[firmware] ready for " FIRMWARE_HARDWARE "\n");
#endif
}

void bsp_gpio_init(uint32_t pin, bsp_gpio_mode_t mode) {
    (void)mode;
#if defined(BOARD_MOCK)
    if (pin < 64u) {
        g_gpio_configured[pin] = true;
    }
#else
    (void)pin;
#endif
}

void bsp_gpio_write(uint32_t pin, bsp_gpio_level_t level) {
#if defined(BOARD_MOCK)
    if (pin < 64u) {
        g_gpio_levels[pin] = (level == BSP_GPIO_HIGH) ? 1 : 0;
    }
#else
    (void)pin;
    (void)level;
#endif
}

bsp_gpio_level_t bsp_gpio_read(uint32_t pin) {
#if defined(BOARD_MOCK)
    if (pin < 64u && g_gpio_configured[pin]) {
        return g_gpio_levels[pin] ? BSP_GPIO_HIGH : BSP_GPIO_LOW;
    }
#else
    (void)pin;
#endif
    return BSP_GPIO_LOW;
}

void bsp_gpio_toggle(uint32_t pin) {
    bsp_gpio_write(pin, bsp_gpio_read(pin) == BSP_GPIO_LOW ? BSP_GPIO_HIGH : BSP_GPIO_LOW);
}

uint32_t bsp_timer_ticks(void) {
#if defined(BOARD_MOCK)
    return (uint32_t)((uint64_t)clock() * 1000u / (uint64_t)CLOCKS_PER_SEC);
#else
    return 0u;
#endif
}

void bsp_timer_delay_ms(uint32_t ms) {
#if defined(BOARD_MOCK)
    clock_t start = clock();
    clock_t target = start + (clock_t)(((uint64_t)ms * (uint64_t)CLOCKS_PER_SEC) / 1000u);
    while (clock() < target) {
    }
#else
    (void)ms;
#endif
}

void bsp_watchdog_kick(void) {
#if defined(BOARD_MOCK)
    /* Host build has no hardware watchdog. */
#endif
}

void bsp_uart_write(const char *text) {
#if defined(BOARD_MOCK)
    if (text != NULL) {
        fputs(text, stdout);
    }
#else
    (void)text;
#endif
}

const char *bsp_hardware_uid(void) {
#if defined(BOARD_MOCK)
    return "MOCK-BOILER-001";
#elif defined(BOARD_ESP8266)
    return "ESP8266-BOILER-01";
#elif defined(BOARD_RPI_PICO)
    return "RPIPICO-BOILER-01";
#else
    return "DEVICE-BOILER-01";
#endif
}

bool bsp_transport_enroll(const char *hardware_uid, const char *device_name,
                          const char *robotfile_yaml) {
#if defined(BOARD_MOCK)
    if (hardware_uid == NULL || device_name == NULL || robotfile_yaml == NULL) {
        return false;
    }
    printf("[mqtt] topic dm/v1/enroll hardware_uid=%s device=%s\n", hardware_uid, device_name);
    printf("[mqtt] subscribed dm/v1/enroll/%s/reply\n", hardware_uid);
    return true;
#else
    (void)hardware_uid;
    (void)device_name;
    (void)robotfile_yaml;
    return false;
#endif
}

bool bsp_transport_heartbeat(uint32_t uptime_s) {
#if defined(BOARD_MOCK)
    printf("[mqtt] heartbeat uptime_s=%u\n", (unsigned)uptime_s);
    return true;
#else
    (void)uptime_s;
    return false;
#endif
}

bool bsp_transport_poll_command(char *command, size_t command_len) {
    (void)command;
    (void)command_len;
    return false;
}

void bsp_transport_command_ack(const char *command, bool accepted) {
#if defined(BOARD_MOCK)
    printf("[mqtt] command_ack command=%s accepted=%s\n", command ? command : "",
           accepted ? "true" : "false");
#else
    (void)command;
    (void)accepted;
#endif
}

void bsp_transport_command_result(const char *command, bool succeeded) {
#if defined(BOARD_MOCK)
    printf("[mqtt] command_result command=%s status=%s\n", command ? command : "",
           succeeded ? "succeeded" : "failed");
#else
    (void)command;
    (void)succeeded;
#endif
}

void bsp_telemetry_send(const char *channel, int32_t temperature_tenths, bool relay_on) {
#if defined(BOARD_MOCK)
    printf("[mqtt] channel_data channel=%s temperature_tenths=%ld relay_on=%s\n",
           channel ? channel : "", (long)temperature_tenths, relay_on ? "true" : "false");
#else
    (void)channel;
    (void)temperature_tenths;
    (void)relay_on;
#endif
}
