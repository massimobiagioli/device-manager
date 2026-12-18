#ifndef TELEMETRY_H
#define TELEMETRY_H

#include <stdbool.h>
#include <stdint.h>

int32_t telemetry_read_temperature(void);
void telemetry_publish(const char *channel, bool relay_on);

#endif
