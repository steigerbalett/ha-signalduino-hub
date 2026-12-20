# Signalduino Hub for HA

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

Use a [SIGNALduino](https://github.com/RFD-FHEM/SIGNALDuino) (433/868 MHz receiver
with CC1101, on an Arduino, ESP8266 or ESP32) in Home Assistant, without FHEM.
The radio logic is [pysignalduino](https://github.com/steigerbalett/pysignalduino),
a port of FHEM's SIGNALduino module: the same protocols and the same results.

[Deutsch](#deutsch) below.

> **State: beta, Phase 6 of the port.** Radios, raw messages, the sensors,
> switches, remotes, doorbells, shutters, FHT thermostats and Wireless M-Bus
> meters of the modules below work. Next: taking over devices from FHEM
> (Phase 7) and more EU protocols (Phase 8).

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
  Several ports at once (`23,24,25,26` or `23-26`) set up all radios of the
  ESP in one go, one radio entry per port.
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

## Devices

Supported (receive), with the logic of the FHEM modules:

| FHEM module | Devices |
|---|---|
| SD_WS | 41 weather sensor protocols (Bresser, TFA, Conrad, Auriol, WH2, ...) |
| SD_WS07, SD_WS09, Hideki, OREGON, CUL_TCM97001 | weather sensors and stations |
| SD_WS_Maverick, SD_AS | BBQ thermometer, Arduino sensors |
| LaCrosse | LaCrosse IT+ (`OK 9`, rfmode Lacrosse_*) and LaCrosseGateway (`OK WS`) |
| CUL_WS, CUL_TX | ELV S300TH/KS300/ASH2200/WS7000, La Crosse TX3 |
| CUL_EM, Revolt | ELV EM 1000 energy monitors, Revolt energy plugs |

A new device is offered after as many messages as FHEM's
*autocreateThreshold* asks for (most: 2 within 180 s), so a single false
reception is not offered. Its values (FHEM readings) become sensors; FHEM's
`state` text and internal readings (DEVTYPE, counters, ...) are there but
disabled. The readings are saved like FHEM's statefile, so CUL_EM counters,
Revolt energy and CUL_TX temperature/humidity go on after a restart.

**Device options** = FHEM attributes, one per line `name value`, for example
`offset-temp -0.5`, `max-deviation-temp 3`, `strangeTempDiff 5`. The words of
FHEM's `define` after the code are attributes with their FHEM names: CUL_WS
`corr1`..`corr4`, CUL_TX `corr minsecs`, CUL_EM `corr1 corr2 CostPerUnit
BasicFeePerMonth`, LaCrosse `corr1 corr2`. The options dialog lists them.

## Switches, remotes and doorbells

| FHEM module | Devices |
|---|---|
| IT | Intertek / Elro / Düwi / HomeEasy (V1, V3, EV1527, HE800, ...) |
| FS20, FS10 | ELV FS20 and FS10 switches and dimmers |
| SD_UT | Universal module: shutters, fans, remotes, gate drives (all SD_UT models) |
| SD_GT | Globaltronics GT-9000 / EMIL (learns the codes of the remote) |
| SD_BELL | Doorbells (Grothe, Heidemann, ...) |
| SD_RSL | Conrad RSL |
| FLAMINGO | Flamingo smoke alarms (**receive only**) |
| RFXX10REC | X10 and X10 security sensors (receive only) |
| PCA301 | PCA301 energy plugs (receive only, as in FHEM with a SIGNALduino) |

Per device: a **switch** (on/off), a **light** (devices that can dim), a
**button** for every other command (disabled when there is a switch or light)
and the event *Button pressed* (remotes and doorbells, event type = the
received command). States are assumed: HA shows the last command sent or
received.

**Add a device that only sends** (like FHEM's `define`): *Add integration >
Signalduino Hub for HA > Device by its FHEM define*, choose the module and enter the words of the
FHEM define after the module, for example IT `0FF00FFF0F FF F0` or FS20
`12341234 11`. Received devices are offered under *Discovered* as before.

**Send radio:** device option *Radio that sends*. *Automatic* = the radio
that last received the device, else any connected radio.

**SD_UT:** a device received as `unknown_please_select_model` has the option
*Model*; the chosen model is added as a device of its own (FHEM `attr model`), the unknown device stays for further unknown messages.

**Smoke alarms are never sent to.** FLAMINGO has no switch; *Testalarm* is
refused, *Counterreset* only resets the reading.

## Shutters and awnings

| FHEM module | Devices |
|---|---|
| SOMFY | Somfy RTS shutters, awnings, switches and remotes (rolling code) |
| Dooya | Dooya / Rohrmotor24 / Nobily and others (protocol 16) |
| SD_Rojaflex | Rojaflex shutters (reports its position) |
| SD_Keeloq | JaroLift (TDEF 2000) and enjoy motors HS (KeeLoq) |
| Siro | Siro shutters (own implementation, see below) |
| Fernotron | Rademacher Fernotron (own implementation, see below) |
| KOPP_FC | Kopp Free Control (send only, no autocreate as in FHEM) |

Per shutter: a **cover** (open, close, stop) and a button for every other
command (prog, go-my, ...; disabled). With the FHEM drive time attributes
`drive-down-time-to-100`, `drive-down-time-to-close`, `drive-up-time-to-open`
and `drive-up-time-to-100` (seconds) the position is estimated while it moves
and the cover can drive to a position: Home Assistant sends the stop when the
position is reached. Without them only open/closed is known. The options
dialog checks the attributes like FHEM (an invalid drive time is refused).
SOMFY `positionInverse 1` makes an awning. Remotes of shutters get the event
*Button pressed*.

The SOMFY rolling code and encryption key, the KOPP_FC block counter and the
Fernotron toggle counters are saved, so a restart does not make the motor
ignore the next command. Add a Somfy shutter like FHEM: *Device by its FHEM
define*, SOMFY `<address> [<enc key> <rolling code>]`; to take over a shutter
from FHEM, enter the address with FHEM's readings `enc_key` and
`rolling_code`.

**SD_Keeloq** needs the manufacturer keys (`MasterLSB`, `MasterMSB`, attribute
`KeeLoq_NLF`) as in FHEM; they are not part of this integration.
**Siro and Fernotron:** the FHEM modules are not available under a free
license, so these are own implementations from the documented protocols;
please report differences.

## Thermostats, window contacts and meters

| FHEM module | Devices |
|---|---|
| FHT | ELV FHT80b room thermostats: **climate** entity |
| CUL_FHTTK | ELV FHT80TF / FHT80TF-2 window contacts (receive only) |
| WMBUS | Wireless M-Bus water, heat, gas and electricity meters (modes S, T, C) |
| IFB | Funkbus / Instafunk remotes of Berker, Gira, Jung (own module, receive only) |

**FHT80b:** current and target temperature, preset auto/manual, *off* =
`desired-temp off`; valve opening (`actuator`), window and low temperature as
own entities. The target temperature changes once the FHT80b confirms it by
radio (as in FHEM), which can take some minutes. The other FHT settings
(week programme, day/night temperature) are diagnostic entities; set them
with the action `send_command` (for example `day-temp 21.5`).

**Wireless M-Bus:** set the radio to `WMBus_S` or `WMBus_T` (rfmode in
FHEM; an ESP SIGNALduino is needed). Encrypted meters need the device option
`AESkey <32 hex digits>` (from the supplier). `volume` and `energy` become
meter sensors, each data block a sensor `<n>_value`, its description is
diagnostic. AES keys are left out of the diagnostics download.

## More devices (own protocols, receive only)

pysignalduino 0.7.0 brings devices that FHEM's SIGNALduino does not know.
Set a radio to the rfmode of the device with the action `set_cc1101`
(`rfmode: Ecowitt_868`); one radio listens to one rfmode, a SIGNALduino with
several radios can cover several.

| rfmode | Devices |
|---|---|
| `Ecowitt_868` | Ecowitt / Fine Offset WS80, WS90, WS85, WH45/WH46 (CO2, PM), WH43, WN34/WN38, WH55 leak sensor |
| `Bresser_6in1`, `Bresser_Garden_433` | Bresser water leakage sensor, Bresser garden soil sensors |
| `LaCrosse_TX31U_868`, `KlimaLogg_868`, `Marbella_868` | LaCrosse TX31U-IT, TFA KlimaLogg Pro, TFA Marbella |
| `CurrentCost_433`, `Sparsnas_868`, `Watchman_433` | CurrentCost EnviR, IKEA Sparsnäs (device option `sensor_id`), Oil Watchman Advanced/Sonic (level distance) |
| `Danfoss_868`, `Elero_868`, `TPMS_433` | Danfoss CFR thermostats, Elero remotes (events only), tire pressure sensors |
| `MAX_868` | eQ-3 MAX! thermostats, wall thermostats, window contacts, eco buttons (sensors, no control) |
| `Cavius_869`, `Hekatron_868`, `BidCos_868` | smoke alarms Cavius, Hekatron Genius Plus X, Homematic HM-SEC-SD-2 |
| `SlowRF` | Auriol 4-LD5661, EMOS E6016, Visonic PowerCode (868.95 MHz), Honeywell ActivLink (868.3 MHz), smoke alarms GS558 / RWM-460 and Kidde |
| `MobileAlerts_868`, `XSense_868` | capture only: no published radio format; packets are in the diagnostics download (or come as the event *Unknown message* with the radio option *No event for undecodable messages* off) |

**Smoke alarms are receive only:** the integration never sends to them, they
have no buttons or switches. A smoke sensor goes back to *off* when the alarm
says so (Hekatron, Homematic, Cavius) or one minute after the last alarm
telegram (GS558). Do not rely on a radio receiver as the only alarm path.

## Moving from FHEM

*Add integration → Signalduino Hub for HA → Take over devices from FHEM*
takes FHEM's `fhem.cfg` and statefile (`log/fhem.save`) as uploaded files, or
pasted text: lines of `fhem.cfg` or the raw definition of devices (FHEMWEB
*Raw definition*, `list -r DEVICE`) with their `define`, `attr` and
`setstate` lines. The uploaded files are not kept. Choose the devices; each
becomes a device entry with

- the define of FHEM (code, address, model words),
- the attributes of the client module as device options (FHEM's own, like
  `room`, `icon` or `IODev`, are left out),
- the alias as name and the first FHEM room as area (only if the device has
  no area yet),
- the readings, so SOMFY's rolling code and key, the KeeLoq counters and the
  CUL_EM/Revolt totals go on.

The summary lists the SIGNALduino radios of `fhem.cfg` (add them as radios),
devices of modules that are not ported yet, and defines the module refused.

**Stop FHEM first** (or delete the devices there): shutters with a rolling
code ignore commands with an old code, so FHEM and Home Assistant must not
both send to the same device. For a parallel run before the move (FHEM
receives, Home Assistant only listens), `pysignalduino compare-fhem-log`
shows where the decoding differs from FHEM's log.

## Options (like the FHEM attributes)

whitelist_IDs, blacklist_IDs, maxMuMsgRepeat, doubleMsgCheck_IDs,
cc1101_frequency, and *Add new devices automatically*. Off (default): a new
device is offered under *Discovered* and can be added or ignored.
*No event for undecodable messages* (default on): messages no protocol
decodes, mostly noise of the receiver, do not trigger the event *Unknown
message*; the last 25 stay in the diagnostics download.

Protection against noise: at most 5 new devices are offered per minute (more
are noise of a receiver; a warning is logged once a minute), devices of
`SD_OOK_Extra` (no checksum, e.g. GS558, Kidde) are offered only after 2
messages within 10 minutes, and a message that keeps Home Assistant busy for
more than 0.1 s is logged as a warning with the raw message.

For all radios (the devices are shared, saving one radio's options sets them
in every radio):

- **longids** as in FHEM: `1` = long ids for all, `0` = none, or a list of
  models (`BresserTemeo,SD_WS07_TH`). Empty (default) = the FHEM default of
  each module, as without the attribute in FHEM. A change applies to devices
  found from then on; devices added before keep their id.
- **minsecs** (default 10 s): a device that sends the same values again
  within this time does not update its entities, which saves database
  entries. Remotes, doorbells and other button presses are not affected.
  The device option `minsecs <seconds>` overrides it per device (`0` = off).

**LaCrosse battery change:** a LaCrosse sensor sends with a new id after a
new battery. Press the button *Battery replaced* of the device, then put in
the battery within 120 seconds: the first new id with the new-battery flag
becomes this device (FHEM's `replaceBatteryForSec`).

## Actions (admin only)

| Action | FHEM |
|---|---|
| `signalduino_hub.send_raw` | `set raw` |
| `signalduino_hub.send_msg` | `set sendMsg`, returns the firmware command |
| `signalduino_hub.get` | `get version/freeram/uptime/cmds/ping/config/ccconf/ccreg/ccpatable`, returns the answer |
| `signalduino_hub.send_command` | `set <device> <command>`, returns the firmware commands |
| `signalduino_hub.set_cc1101` | `set cc1101_freq/bWidth/rAmpl/sens/patable/dataRate/deviatn/reg`, `attr rfmode`, `set rfmodeTemp` |

```yaml
action: signalduino_hub.set_cc1101
data:
  config_entry_id: 0123456789abcdef
  rfmode: Lacrosse_mode1
```

## Diagnostics

The diagnostics download of a device has its attributes and readings (like
FHEM's `list`). The diagnostics download of a radio has the firmware, CC1101 configuration,
protocol list (RFFHEM commit) and the last 50 messages, plus the last 25 raw
messages no protocol decoded. Please attach it to issues about new devices.

## License

GPL-3.0-or-later, like FHEM SIGNALduino. The icon contains the FHEM logo
(house with smile) of the [FHEM project](https://fhem.de), drawn after
`www/images/default/fhemicon.png` of the FHEM repository.

---

## Deutsch

Einen [SIGNALduino](https://github.com/RFD-FHEM/SIGNALDuino) (433/868-MHz-Empfänger
mit CC1101 an Arduino, ESP8266 oder ESP32) in Home Assistant nutzen, ohne FHEM.
Die Funklogik steckt in [pysignalduino](https://github.com/steigerbalett/pysignalduino),
einem Port des SIGNALduino-Moduls von FHEM: dieselben Protokolle, dieselben Ergebnisse.

> **Stand: Beta, Phase 6 des Ports.** Funkmodule, Rohnachrichten, Sensoren, Schalter,
> Fernbedienungen, Klingeln, Rollläden, FHT-Thermostate und Wireless-M-Bus-Zähler der Module unten
> funktionieren. Als Nächstes: Geräte aus FHEM übernehmen (Phase 7) und weitere EU-Protokolle (Phase 8).

**Installation:** In HACS `https://github.com/steigerbalett/ha-signalduino-hub` als
benutzerdefiniertes Repository (Typ Integration) hinzufügen, installieren, Home Assistant
neu starten. Mindestversion 2026.10.

**Funkmodul hinzufügen:** Ein ESP mit der
[SIGNALDuino-Firmware von steigerbalett](https://github.com/steigerbalett/SIGNALDuino)
(ab dem Release mit mDNS) erscheint mit jedem Funkmodul unter *Einstellungen > Geräte & Dienste > Entdeckt*.
Sonst *Integration hinzufügen > Signalduino Hub for HA* und *Netzwerk* (Host und Telnet-Port 23,
24-26 für Modul 2-4; mehrere Ports auf einmal wie `23,24,25,26` oder `23-26` richten alle Funkmodule
des ESP in einem Schritt ein, je Port ein Funkmodul) oder *USB* (serielle Schnittstelle, 57600 Baud). Ein Funkmodul kann nur
ein Programm nutzen: das SIGNALduino-Gerät in FHEM vorher stoppen.

**Je Funkmodul:** Verbindung, Firmware, letzter RSSI, Nachrichten pro Minute, Nachrichten
(deaktiviert), CC1101-Frequenz (Attribute: Bandbreite, rAmpl, Empfindlichkeit, Datenrate,
Modulation, patable, rfmode) und das Ereignis *Unbekannte Nachricht* (`dmsg`: ein Protokoll hat
sie dekodiert, es gibt noch kein Gerätemodul; `undecoded`: kein Protokoll hat sie dekodiert).
Jede dekodierte Nachricht löst außerdem das Ereignis `signalduino_hub_message` aus (siehe Beispiel
oben). Empfangen mehrere Funkmodule dieselbe Aussendung, wird sie nur einmal weitergegeben.

**Geräte (Empfang)** mit der Logik der FHEM-Module: SD_WS (41 Wettersensor-Protokolle),
SD_WS07, SD_WS09, Hideki, OREGON, CUL_TCM97001, SD_WS_Maverick, SD_AS, LaCrosse (IT+ `OK 9` und
LaCrosseGateway `OK WS`), CUL_WS, CUL_TX, CUL_EM, Revolt. Ein neues Gerät wird erst angeboten,
wenn es so oft empfangen wurde wie FHEMs *autocreateThreshold* verlangt (meist 2-mal in 180 s).
Seine Werte (FHEM-Readings) werden Sensoren; der `state`-Text und interne Readings (DEVTYPE,
Zähler, ...) sind vorhanden, aber deaktiviert. Die Readings werden wie FHEMs Statefile gespeichert,
damit CUL_EM-Zähler, Revolt-Energie und CUL_TX-Temperatur/Feuchte nach einem Neustart weiterlaufen.

**Geräteoptionen** = FHEM-Attribute, eins pro Zeile `Name Wert`, z. B. `offset-temp -0.5`,
`max-deviation-temp 3`, `strangeTempDiff 5`. Die Worte nach dem Code im FHEM-`define` sind
Attribute mit ihren FHEM-Namen: CUL_WS `corr1`..`corr4`, CUL_TX `corr minsecs`, CUL_EM
`corr1 corr2 CostPerUnit BasicFeePerMonth`, LaCrosse `corr1 corr2`. Der Optionen-Dialog zeigt sie an.

**Schalter, Fernbedienungen, Klingeln:** IT (Intertechno/Elro/Düwi, V1, V3, EV1527, HE800 ...),
FS20, FS10, SD_UT (Rollläden, Ventilatoren, Fernbedienungen, Torantriebe; alle SD_UT-Modelle),
SD_GT (GT-9000/EMIL, lernt die Codes der Fernbedienung), SD_BELL (Klingeln), SD_RSL (Conrad RSL),
FLAMINGO (Rauchmelder, **nur Empfang**), RFXX10REC (X10, nur Empfang), PCA301 (nur Empfang, wie in
FHEM mit SIGNALduino). Je Gerät: ein **Schalter** (an/aus), ein **Licht** (dimmbare Geräte), ein
**Taster** für jeden weiteren Befehl (deaktiviert, wenn es Schalter oder Licht gibt) und das Ereignis
*Taste gedrückt* (Fernbedienungen, Klingeln; Ereignistyp = empfangener Befehl). Der Zustand ist
angenommen: HA zeigt den zuletzt gesendeten oder empfangenen Befehl.

**Gerät anlegen, das nur sendet** (wie FHEMs `define`): *Integration hinzufügen > Signalduino Hub
for HA > Gerät per FHEM-define*, Modul wählen und die Worte des FHEM-define nach dem Modul eingeben, z. B. IT
`0FF00FFF0F FF F0` oder FS20 `12341234 11`. Empfangene Geräte erscheinen wie bisher unter *Entdeckt*.

**Sendendes Funkmodul:** Geräteoption *Sendendes Funkmodul*. *Automatisch* = das Funkmodul, das
das Gerät zuletzt empfangen hat, sonst ein verbundenes. **SD_UT:** Ein als
`unknown_please_select_model` empfangenes Gerät hat die Option *Modell*; die Auswahl legt ein eigenes Gerät
mit diesem Modell an (FHEM `attr model`), das unbekannte Gerät bleibt für weitere unbekannte Nachrichten.

**An Rauchmelder wird nie gesendet.** FLAMINGO hat keinen Schalter; *Testalarm* wird abgelehnt,
*Counterreset* setzt nur das Reading zurück.

**Rollläden und Markisen:** SOMFY (RTS, Rolling Code; Rollläden, Markisen, Schalter,
Fernbedienungen), Dooya (Protokoll 16), SD_Rojaflex (meldet seine Position), SD_Keeloq (JaroLift
TDEF 2000, enjoy motors HS), Siro, Fernotron (Rademacher), KOPP_FC (nur Senden, wie in FHEM ohne
autocreate). Je Rollladen: eine **Abdeckung** (öffnen, schließen, stopp) und ein Taster für jeden
weiteren Befehl (prog, go-my, ...; deaktiviert). Mit den FHEM-Fahrzeit-Attributen
`drive-down-time-to-100`, `drive-down-time-to-close`, `drive-up-time-to-open`,
`drive-up-time-to-100` (Sekunden) wird die Position während der Fahrt geschätzt und eine Position
kann angefahren werden: Home Assistant sendet den Stopp, wenn sie erreicht ist. Ohne sie ist nur
offen/geschlossen bekannt. Der Optionen-Dialog prüft die Attribute wie FHEM. SOMFY
`positionInverse 1` = Markise. Fernbedienungen von Rollläden haben das Ereignis *Taste gedrückt*.

Rolling Code und Schlüssel von SOMFY, der Blockzähler von KOPP_FC und die Toggle-Zähler von
Fernotron werden gespeichert, damit der Motor nach einem Neustart den nächsten Befehl nicht
verwirft. Einen Somfy-Rollladen aus FHEM übernehmen: *Gerät per FHEM-define*, SOMFY
`<Adresse> <enc_key> <rolling_code>` mit den Readings aus FHEM.

**Thermostate, Fensterkontakte, Zähler:** FHT (FHT80b, als **Klima**-Entität: Ist- und Solltemperatur,
Voreinstellung auto/manual, *aus* = `desired-temp off`; Ventilöffnung, Fenster und Kältewarnung als
eigene Entitäten; die Solltemperatur ändert sich erst, wenn das FHT80b sie per Funk bestätigt), CUL_FHTTK
(FHT80TF-Fensterkontakte, nur Empfang), WMBUS (Wireless-M-Bus-Zähler für Wasser, Wärme, Gas und Strom,
Modi S, T, C; Funkmodul auf `WMBus_S` oder `WMBus_T`, ein ESP-SIGNALduino ist nötig; verschlüsselte
Zähler brauchen die Geräteoption `AESkey <32 Hex-Ziffern>`), IFB (Funkbus/Instafunk von Berker, Gira,
Jung; eigenes Modul, nur Empfang). AES- und KeeLoq-Schlüssel stehen nicht im Diagnose-Download.

**SD_Keeloq** braucht wie in FHEM die Herstellerschlüssel (`MasterLSB`, `MasterMSB`, Attribut
`KeeLoq_NLF`); sie sind nicht Teil der Integration. **Siro und Fernotron:** Die FHEM-Module gibt es
nicht unter einer freien Lizenz, deshalb sind es eigene Umsetzungen nach den dokumentierten
Protokollen; Abweichungen bitte melden.

**Weitere Geräte (eigene Protokolle, nur Empfang):** Mit pysignalduino 0.7.0 kommen Geräte dazu, die
der SIGNALduino in FHEM nicht kennt. Das Funkmodul mit der Aktion `set_cc1101` auf den rfmode des Geräts
stellen (z. B. `rfmode: Ecowitt_868`); ein Funkmodul hört einen rfmode, ein SIGNALduino mit mehreren
Funkmodulen mehrere. `Ecowitt_868`: Ecowitt/Fine Offset WS80, WS90, WS85, WH45/WH46 (CO2, Feinstaub),
WH43, WN34/WN38, WH55 (Wassermelder). `Bresser_6in1`/`Bresser_Garden_433`: Bresser Wassermelder und
Bodenfeuchtesensoren. `LaCrosse_TX31U_868`, `KlimaLogg_868`, `Marbella_868`: LaCrosse TX31U-IT, TFA KlimaLogg
Pro, TFA Marbella. `CurrentCost_433`, `Sparsnas_868` (Geräteoption `sensor_id`), `Watchman_433`
(Öltank-Füllstand als Abstand). `Danfoss_868` (CFR-Thermostate), `Elero_868` (Fernbedienungen, nur
Ereignisse), `TPMS_433` (Reifendrucksensoren). `MAX_868`: eQ-3 MAX! Thermostate, Wandthermostate,
Fensterkontakte, Eco-Taster (nur Sensoren, keine Steuerung). Rauchmelder: `Cavius_869`, `Hekatron_868`
(Genius Plus X), `BidCos_868` (Homematic HM-SEC-SD-2), in `SlowRF` GS558/RWM-460 und Kidde; außerdem in
`SlowRF` Auriol 4-LD5661, EMOS E6016, Visonic PowerCode (868,95 MHz) und Honeywell ActivLink (868,3 MHz).
`MobileAlerts_868` und `XSense_868` zeichnen nur auf: das Funkformat ist nicht veröffentlicht, die Pakete
stehen im Diagnose-Download (oder kommen als Ereignis *Unbekannte Nachricht*, wenn die Option *Kein Ereignis für nicht dekodierbare Nachrichten* aus ist). **Rauchmelder nur Empfang:** Die Integration sendet nie an
Rauchmelder, sie haben keine Taster oder Schalter. Ein Funkempfänger ist kein Ersatz für die eigene
Alarmierung der Melder.

**Umzug von FHEM:** *Integration hinzufügen → Signalduino Hub for HA → Geräte aus FHEM übernehmen* nimmt
`fhem.cfg` und das Statefile (`log/fhem.save`) als hochgeladene Dateien oder eingefügten Text: Zeilen
aus `fhem.cfg` oder die Raw definition von Geräten (FHEMWEB *Raw definition*, `list -r GERÄT`) mit ihren
`define`-, `attr`- und `setstate`-Zeilen. Hochgeladene Dateien werden nicht aufbewahrt. Die ausgewählten Geräte
werden mit dem define von FHEM, den Attributen des Moduls als Geräteoptionen (FHEM-eigene wie `room`,
`icon`, `IODev` entfallen), dem alias als Namen, dem ersten FHEM-Raum als Bereich und den Readings
angelegt; so laufen SOMFY-Rolling-Code und -Schlüssel, KeeLoq-Zähler und CUL_EM/Revolt-Summen weiter.
Die Zusammenfassung nennt die SIGNALduino-Funkmodule aus `fhem.cfg` (hier als Funkmodul hinzufügen),
noch nicht portierte Module und abgelehnte defines. **Vorher FHEM stoppen** (oder die Geräte dort
löschen): Rollläden mit Rolling Code ignorieren Befehle mit altem Code, FHEM und Home Assistant dürfen
nicht beide an dasselbe Gerät senden. Für einen Parallelbetrieb vor dem Umzug zeigt
`pysignalduino compare-fhem-log`, wo die Dekodierung vom FHEM-Log abweicht.

**Optionen** wie die FHEM-Attribute: whitelist_IDs, blacklist_IDs, maxMuMsgRepeat,
doubleMsgCheck_IDs, cc1101_frequency und *Neue Geräte automatisch hinzufügen*. Aus (Standard):
ein neues Gerät erscheint unter *Entdeckt* und kann hinzugefügt oder ignoriert werden.
*Kein Ereignis für nicht dekodierbare Nachrichten* (Standard an): Nachrichten, die kein Protokoll
dekodiert (meist Rauschen), lösen kein Ereignis *Unbekannte Nachricht* aus; die letzten 25 stehen im
Diagnose-Download.
Schutz gegen Rauschen: höchstens 5 neue Geräte pro Minute werden angeboten (mehr ist Rauschen eines
Empfängers; eine Warnung pro Minute im Log), Geräte von `SD_OOK_Extra` (ohne Prüfsumme, z. B. GS558,
Kidde) erst nach 2 Nachrichten in 10 Minuten, und eine Nachricht, die Home Assistant länger als 0,1 s
beschäftigt, wird mit der Rohnachricht als Warnung geloggt.
Für alle Funkmodule gemeinsam (die Geräte teilen sich alle Funkmodule; gespeichert wird in jedem):
**longids** wie in FHEM (`1` = alle, `0` = keine, oder Modelle mit Komma; leer = FHEM-Standard je Modul).
Eine Änderung gilt für ab dann gefundene Geräte, vorhandene behalten ihre ID. **minsecs** (Standard 10 s):
Sendet ein Gerät innerhalb dieser Zeit dieselben Werte erneut, werden seine Entitäten nicht aktualisiert
(weniger Datenbankeinträge). Tastendrücke von Fernbedienungen und Klingeln sind ausgenommen. Je Gerät
mit der Geräteoption `minsecs <Sekunden>` änderbar (`0` = aus).

**LaCrosse-Batteriewechsel:** Nach einem Batteriewechsel sendet ein LaCrosse-Sensor mit neuer ID. Den
Taster *Batterie gewechselt* des Geräts drücken und innerhalb von 120 Sekunden die Batterie einlegen: die
erste neue ID mit Neue-Batterie-Kennung wird zu diesem Gerät (FHEM `replaceBatteryForSec`).

**Aktionen (nur Admin):** `send_raw` (FHEM `set raw`), `send_msg` (`set sendMsg`), `get`
(`get ...`, gibt die Antwort zurück), `set_cc1101` (`set cc1101_*`, `attr rfmode`, `set rfmodeTemp`), `send_command` (`set <Gerät> <Befehl>`,
gibt die Firmware-Befehle zurück).

**Diagnose:** Der Diagnose-Download eines Geräts enthält seine Attribute und Readings (wie FHEMs
`list`). Der Diagnose-Download eines Funkmoduls enthält Firmware, CC1101-Konfiguration,
Protokollliste (RFFHEM-Commit), die letzten 50 Nachrichten und die letzten 25 nicht dekodierten
Rohnachrichten. Bitte bei Issues zu neuen Geräten anhängen.

**Icon:** Das Icon enthält das FHEM-Logo (Haus mit Lächeln) des [FHEM-Projekts](https://fhem.de),
nachgezeichnet nach `www/images/default/fhemicon.png` aus dem FHEM-Repository.
