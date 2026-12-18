#include "mqtt_client.h"

#include "bsp.h"
#include "robotfile.h"

/* All MQTT topics, TLS and envelope encoding live behind the BSP transport
 * boundary; see .docs/mqtt-topics.md and .docs/bare-metal-c.md. The device
 * token is never printed or stored in plain text in logs. */

bool mqtt_client_enroll(const char *hardware_uid, const char *device_name) {
    if (hardware_uid == NULL || device_name == NULL) {
        return false;
    }
    return bsp_transport_enroll(hardware_uid, device_name, ROBOTFILE_YAML);
}

bool mqtt_client_send_heartbeat(uint32_t uptime_s) {
    return bsp_transport_heartbeat(uptime_s);
}

bool mqtt_client_poll_command(char *command, size_t command_len) {
    return bsp_transport_poll_command(command, command_len);
}

void mqtt_client_ack_command(const char *command, bool accepted) {
    bsp_transport_command_ack(command, accepted);
}

void mqtt_client_complete_command(const char *command, bool succeeded) {
    bsp_transport_command_result(command, succeeded);
}

void mqtt_client_send_telemetry(const char *channel, int32_t temperature_tenths, bool relay_on) {
    bsp_telemetry_send(channel, temperature_tenths, relay_on);
}
