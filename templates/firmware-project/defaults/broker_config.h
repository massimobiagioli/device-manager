#ifndef BROKER_CONFIG_H
#define BROKER_CONFIG_H

/*
 * Configurazione del broker del simulatore (test-lab).
 * Connessione MQTT over TLS sulla 8883; nessun segreto nel codice.
 */
#define BROKER_HOST "magicbox.local"
#define BROKER_PORT 8883
#define BROKER_TLS 1
#define BROKER_TOPIC "magicbox/devices/serra-intelligente/events"
#define BROKER_LED_CHANGED_MESSAGE "led value changed"
#define BROKER_LED_VALUE_KEY "new value"

static const char BROKER_CONFIG_TOPIC[] = "magicbox/devices/serra-intelligente/events";
static const char BROKER_EVENT_FORMAT[] = "led value changed: new value=%d";

#endif
