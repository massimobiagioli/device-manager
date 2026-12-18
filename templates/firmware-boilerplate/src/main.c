/* Device Manager firmware {{FIRMWARE_CODE}} · {{HARDWARE_CODE}} · {{FIRMWARE_VERSION}}
 * Bare-metal C11 application loop: init, enroll, poll commands, telemetry,
 * heartbeat and watchdog. No Arduino, no C++, no MicroPython.
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "bsp.h"
#include "commands.h"
#include "firmware_config.h"
#include "mqtt_client.h"
#include "telemetry.h"

static volatile bool g_relay_on = false;

int main(void) {
    uint32_t now = 0u;
    uint32_t last_telemetry = 0u;
    uint32_t last_heartbeat = 0u;
    char command[32];

    bsp_init();
    bsp_gpio_init(RELAY_PIN, BSP_GPIO_MODE_OUTPUT);
    bsp_gpio_init(SENSOR_PIN, BSP_GPIO_MODE_INPUT);
    bsp_gpio_write(RELAY_PIN, BSP_GPIO_LOW);

    (void)mqtt_client_enroll(bsp_hardware_uid(), "Device Manager boilerplate");

    for (;;) {
        if (mqtt_client_poll_command(command, sizeof(command))) {
            bool ok = commands_handle(command, &g_relay_on);
            mqtt_client_ack_command(command, ok);
        }

        now = bsp_timer_ticks();
        if ((uint32_t)(now - last_telemetry) >= 1000u) {
            last_telemetry = now;
            g_relay_on = bsp_gpio_read(RELAY_PIN) != BSP_GPIO_LOW;
            telemetry_publish(TELEMETRY_CHANNEL, g_relay_on);
        }
        if ((uint32_t)(now - last_heartbeat) >= (HEARTBEAT_INTERVAL_S * 1000u)) {
            last_heartbeat = now;
            (void)mqtt_client_send_heartbeat(now / 1000u);
        }
        bsp_watchdog_kick();
        bsp_timer_delay_ms(10u);
    }
    return 0;
}
