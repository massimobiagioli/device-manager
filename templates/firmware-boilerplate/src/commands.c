#include "commands.h"

#include <string.h>

#include "bsp.h"
#include "firmware_config.h"
#include "mqtt_client.h"
#include "telemetry.h"

bool commands_handle(const char *command, bool *relay_on) {
    if (command == NULL || relay_on == NULL) {
        return false;
    }
    if (strncmp(command, COMMAND_SET_RELAY, strlen(COMMAND_SET_RELAY)) == 0) {
        bool requested_on = (strstr(command, "on") != NULL) || (strstr(command, "true") != NULL) ||
                            (strstr(command, "1") != NULL);
        *relay_on = requested_on;
        bsp_gpio_write(RELAY_PIN, requested_on ? BSP_GPIO_HIGH : BSP_GPIO_LOW);
        mqtt_client_complete_command(command, true);
        return true;
    }
    if (strcmp(command, COMMAND_READ_SENSOR) == 0) {
        telemetry_publish(TELEMETRY_CHANNEL, *relay_on);
        mqtt_client_complete_command(command, true);
        return true;
    }
    mqtt_client_complete_command(command, false);
    return false;
}
