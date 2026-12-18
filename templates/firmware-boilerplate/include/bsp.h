#ifndef BSP_H
#define BSP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Minimal Board Support Package contract.
 * Application, startup, superloop, GPIO logic and the static RobotFile are
 * bare-metal C11. Bind these functions to the board SDK/vendor ROM for real
 * Wi-Fi/TLS transport; src/bsp.c contains a portable host/MOCK implementation.
 */

typedef enum {
    BSP_GPIO_LOW = 0,
    BSP_GPIO_HIGH = 1
} bsp_gpio_level_t;

typedef enum {
    BSP_GPIO_MODE_INPUT = 0,
    BSP_GPIO_MODE_OUTPUT = 1
} bsp_gpio_mode_t;

void bsp_init(void);
void bsp_gpio_init(uint32_t pin, bsp_gpio_mode_t mode);
void bsp_gpio_write(uint32_t pin, bsp_gpio_level_t level);
bsp_gpio_level_t bsp_gpio_read(uint32_t pin);
void bsp_gpio_toggle(uint32_t pin);
uint32_t bsp_timer_ticks(void);
void bsp_timer_delay_ms(uint32_t ms);
void bsp_watchdog_kick(void);
void bsp_uart_write(const char *text);
const char *bsp_hardware_uid(void);

/* MQTT/TLS transport boundary (device -> server magicbox.local:8883). */
bool bsp_transport_enroll(const char *hardware_uid, const char *device_name,
                          const char *robotfile_yaml);
bool bsp_transport_heartbeat(uint32_t uptime_s);
bool bsp_transport_poll_command(char *command, size_t command_len);
void bsp_transport_command_ack(const char *command, bool accepted);
void bsp_transport_command_result(const char *command, bool succeeded);
void bsp_telemetry_send(const char *channel, int32_t temperature_tenths, bool relay_on);

#endif
