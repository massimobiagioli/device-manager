#ifndef MQTT_CLIENT_H
#define MQTT_CLIENT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Device Manager MQTT v1 transport wrapper (magicbox.local:8883, TLS). */
bool mqtt_client_enroll(const char *hardware_uid, const char *device_name);
bool mqtt_client_send_heartbeat(uint32_t uptime_s);
bool mqtt_client_poll_command(char *command, size_t command_len);
void mqtt_client_ack_command(const char *command, bool accepted);
void mqtt_client_complete_command(const char *command, bool succeeded);
void mqtt_client_send_telemetry(const char *channel, int32_t temperature_tenths, bool relay_on);

#endif
