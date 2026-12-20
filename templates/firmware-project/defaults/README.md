# Progetto simulatore {{HARDWARE_CODE}} {{FIRMWARE_VERSION}}

Firmware C11 per esecuzione diretta sull'hardware, senza sistema operativo, del simulatore di circuiti Device Manager.

## Compila e carica (VS Code)

1. Apri questa cartella in VS Code.
2. Nel terminale esegui `make flash` (scheda {{HARDWARE_CODE}}) oppure `make flash HW=MOCK` per la scheda virtuale di prova.
3. `make run HW=MOCK` avvia il firmware su questo computer; `make doctor` controlla gli strumenti installati.

In VS Code puoi anche usare **Terminale → Esegui attività di compilazione** (attività `Firmware: flash`).

## File del progetto

- `src/main.c`: avvio, ciclo principale, logica GPIO e pubblicazione degli eventi.
- `src/robotfile.h`: RobotFile YAML statico nella costante `static const char ROBOTFILE_YAML[]`.
- `robotfile.yaml`: lo stesso RobotFile in YAML, modificabile.
- `include/broker_config.h`: configurazione del server MQTT simulato (indirizzo, argomento e formato del messaggio).
- `include/bsp.h`: interfaccia BSP di sola lettura (GPIO, temporizzatore, UART, sorveglianza anti-blocco e trasporto).
- `src/bsp.c`: implementazione BSP per la scheda virtuale (MOCK) e punti di aggancio per le schede reali.
- `AGENTS.md`, `.docs/`, `.agents/`: istruzioni e documentazione per sviluppatori e assistenti AI.
- `project.json`: circuito e impostazioni per reimportare il progetto nel simulatore.
- `README.md`: questo documento.

## Comportamento della simulazione

- **RUN** avvia il firmware e rende il circuito interattivo.
- Cliccando il pulsante il LED cambia stato (acceso/spento).
- All’avvio **RUN** il simulatore mostra la connessione al server MQTT `magicbox.local:8883`
  (TLS, sessione di prova) e lo stato connesso nella pulsantiera.
- A ogni cambio del LED viene inviato un messaggio al server MQTT sull’argomento
  `magicbox/devices/serra-intelligente/events`: `led value changed: new value=1`
  oppure `led value changed: new value=0`. La console seriale indica chiaramente
  l’invio al server e il contenuto del messaggio pubblicato.
- **STOP** spegne il LED, azzera la simulazione e torna alla modalità di progetto.
- Nessuna credenziale o segreto deve essere salvato nei file del progetto.

## Esporta e importa il progetto

- **Esporta progetto** (simulatore) e **Scarica Boilerplate** (catalogo firmware) scaricano lo stesso pacchetto: stessa struttura, stessi file, stesso `Makefile`.
- Modifica `src/main.c`, `robotfile.yaml` (che rigenera `src/robotfile.h`), `include/broker_config.h` o `README.md`, poi usa **Importa progetto** nel simulatore.
- `include/bsp.h` è di sola lettura e viene normalizzato dal simulatore.
