#include "telemetry.h"

#include "firmware_config.h"
#include "mqtt_client.h"

int32_t telemetry_read_temperature(void) {
    /* Replace with the real sensor/bare-metal ADC read for the board. */
    (void)SENSOR_PIN;
    return 245; /* 24.5 degC in tenths */
}

void telemetry_publish(const char *channel, bool relay_on) {
    mqtt_client_send_telemetry(channel, telemetry_read_temperature(), relay_on);
    (void)FIRMWARE_CODE;
    (void)FIRMWARE_HARDWARE;
    (void)FIRMWARE_VERSION;
}
