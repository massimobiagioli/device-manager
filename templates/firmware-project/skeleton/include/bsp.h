#ifndef BSP_H
#define BSP_H

#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>

typedef enum {
  BSP_GPIO_MODE_INPUT = 0,
  BSP_GPIO_MODE_OUTPUT = 1
} bsp_gpio_mode_t;

typedef enum {
  BSP_GPIO_LOW = 0,
  BSP_GPIO_HIGH = 1
} bsp_gpio_level_t;

void bsp_init(void);
void bsp_gpio_init(uint8_t pin, bsp_gpio_mode_t mode);
void bsp_gpio_write(uint8_t pin, bsp_gpio_level_t level);
bsp_gpio_level_t bsp_gpio_read(uint8_t pin);
void bsp_gpio_toggle(uint8_t pin);
uint32_t bsp_timer_ticks(void);
void bsp_timer_delay_ms(uint32_t milliseconds);
void bsp_watchdog_kick(void);
void bsp_uart_write(const char *text);
bool bsp_transport_poll_command(char *command, size_t capacity);
void bsp_transport_command_ack(const char *command, bool accepted);
void bsp_transport_command_result(const char *command, bool succeeded);
void bsp_telemetry_send(const char *channel, int32_t temperature_tenths, bool relay_on);

#endif
