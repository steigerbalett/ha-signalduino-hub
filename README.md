# Signalduino Hub for HA

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

Use a [SIGNALduino](https://github.com/RFD-FHEM/SIGNALDuino) (433/868 MHz receiver
with CC1101, on an Arduino, ESP8266 or ESP32) in Home Assistant, without FHEM.
The radio logic is [pysignalduino](https://github.com/steigerbalett/pysignalduino),
a port of FHEM's SIGNALduino module: the same protocols and the same results.

[Deutsch](#deutsch) below.

> **State: beta, Phase 2 of the port.** Radios, raw messages, sending and the
> device management work. The device modules (weather sensors, remotes, ...)
> follow from Phase 3 on. Until then every message is available as event.

## Install

HACS: add `https://github.com/steigerbalett/ha-signalduino-hub` as custom
repository (type integration), install, restart Home Assistant.
Minimum Home Assistant version: 2026.10.

## Add a radio

- **ESP with the [SIGNALDuino firmware of steigerbalett](https://github.com/steigerbalett/SIGNALDuino)**
  (from the release with mDNS): every radio of the ESP appears under
  *Settings > Devices & services > Discovered*.
- **Other ESP firmware**: *Add integration > Signalduino Hub for HA > Network*,
  host and telnet port (23; 24-26 for radios 2-4 of the multi-radio firmware).
- **USB**: *Add integration > Signalduino Hub for HA > USB*, serial port,
  57600 baud.

A radio can only be used by one program. Stop FHEM's SIGNALduino device first
(or give FHEM another radio).

## What you get per radio

| Entity | |
|---|---|
| Connection | connected and initialized |
| Firmware | answer to `V` |
| Last RSSI, Messages per minute, Messages (disabled) | |
| CC1101 frequency | attributes: bandwidth, rAmpl, sensitivity, data rate, modulation, patable, rfmode |
| Unknown message (event) | `dmsg`: a protocol decoded it, no device module yet; `undecoded`: no protocol decoded it |

Every decoded message also fires the event `signalduino_hub_message` with
`radio`, `protocol`, `dmsg`, `rssi` and `module`, for example for a remote:

```yaml
triggers:
  - trigger: event
    event_type: signalduino_hub_message
    event_data:
      dmsg: "P3#00000FFFF0FF"
```

A transmission received by several radios is passed on once.

## Options (like the FHEM attributes)

whitelist_IDs, blacklist_IDs, maxMuMsgRepeat, doubleMsgCheck_IDs,
cc1101_frequency, and *Add new devices automatically*. Off (default): a new
device is offered under *Discovered* and can be added or ignored.

## Actions (admin only)

| Action | FHEM |
|---|---|
| `signalduino_hub.send_raw` | `set raw` |
| `signalduino_hub.send_msg` | `set sendMsg`, returns the firmware command |
| `signalduino_hub.get` | `get version/freeram/uptime/cmds/ping/config/ccconf/ccreg/ccpatable`, returns the answer |
| `signalduino_hub.set_cc1101` | `set cc1101_freq/bWidth/rAmpl/sens/patable/dataRate/deviatn/reg`, `attr rfmode`, `set rfmodeTemp` |

```yaml
action: signalduino_hub.set_cc1101
data:
  config_entry_id: 0123456789abcdef
  rfmode: Lacrosse_mode1
```

## Diagnostics

The diagnostics download of a radio has the firmware, CC1101 configuration,
protocol list (RFFHEM commit) and the last 50 messages, plus the last 25 raw
messages no protocol decoded. Please attach it to issues about new devices.

## License

GPL-3.0-or-later, like FHEM SIGNALduino.

---

## Deutsch

Einen [SIGNALduino](https://github.com/RFD-FHEM/SIGNALDuino) (433/868-MHz-Empfänger
mit CC1101 an Arduino, ESP8266 oder ESP32) in Home Assistant nutzen, ohne FHEM.
Die Funklogik steckt in [pysignalduino](https://github.com/steigerbalett/pysignalduino),
einem Port des SIGNALduino-Moduls von FHEM: dieselben Protokolle, dieselben Ergebnisse.

> **Stand: Beta, Phase 2 des Ports.** Funkmodule, Rohnachrichten, Senden und die
> Geräteverwaltung funktionieren. Die Gerätemodule (Wettersensoren, Fernbedienungen, ...)
> folgen ab Phase 3. Bis dahin steht jede Nachricht als Ereignis zur Verfügung.

**Installation:** In HACS `https://github.com/steigerbalett/ha-signalduino-hub` als
benutzerdefiniertes Repository (Typ Integration) hinzufügen, installieren, Home Assistant
neu starten. Mindestversion 2026.10.

**Funkmodul hinzufügen:** Ein ESP mit der
[SIGNALDuino-Firmware von steigerbalett](https://github.com/steigerbalett/SIGNALDuino)
(ab dem Release mit mDNS) erscheint mit jedem Funkmodul unter *Einstellungen > Geräte & Dienste > Entdeckt*.
Sonst *Integration hinzufügen > Signalduino Hub for HA* und *Netzwerk* (Host und Telnet-Port 23,
24-26 für Modul 2-4) oder *USB* (serielle Schnittstelle, 57600 Baud). Ein Funkmodul kann nur
ein Programm nutzen: das SIGNALduino-Gerät in FHEM vorher stoppen.

**Je Funkmodul:** Verbindung, Firmware, letzter RSSI, Nachrichten pro Minute, Nachrichten
(deaktiviert), CC1101-Frequenz (Attribute: Bandbreite, rAmpl, Empfindlichkeit, Datenrate,
Modulation, patable, rfmode) und das Ereignis *Unbekannte Nachricht* (`dmsg`: ein Protokoll hat
sie dekodiert, es gibt noch kein Gerätemodul; `undecoded`: kein Protokoll hat sie dekodiert).
Jede dekodierte Nachricht löst außerdem das Ereignis `signalduino_hub_message` aus (siehe Beispiel
oben). Empfangen mehrere Funkmodule dieselbe Aussendung, wird sie nur einmal weitergegeben.

**Optionen** wie die FHEM-Attribute: whitelist_IDs, blacklist_IDs, maxMuMsgRepeat,
doubleMsgCheck_IDs, cc1101_frequency und *Neue Geräte automatisch hinzufügen*. Aus (Standard):
ein neues Gerät erscheint unter *Entdeckt* und kann hinzugefügt oder ignoriert werden.

**Aktionen (nur Admin):** `send_raw` (FHEM `set raw`), `send_msg` (`set sendMsg`), `get`
(`get ...`, gibt die Antwort zurück), `set_cc1101` (`set cc1101_*`, `attr rfmode`, `set rfmodeTemp`).

**Diagnose:** Der Diagnose-Download eines Funkmoduls enthält Firmware, CC1101-Konfiguration,
Protokollliste (RFFHEM-Commit), die letzten 50 Nachrichten und die letzten 25 nicht dekodierten
Rohnachrichten. Bitte bei Issues zu neuen Geräten anhängen.
