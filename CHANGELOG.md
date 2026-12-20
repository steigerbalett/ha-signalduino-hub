# Changelog

## 2026.12.1-beta.12

- Fix: Home Assistant became unreachable about a minute after the radios
  were enabled. Receiver noise of alternating pulses made the pattern search
  of pysignalduino run for hours in the event loop (pysignalduino 0.7.1).
- An error while decoding a message is logged; the radio stays connected.
- The client modules and their data files load in the executor, also when a
  device is added before the integration was set up.
- The module timers stop when the last entry of the integration is unloaded.
- Diagnostics: the rolling code and key of SOMFY remotes are redacted.

## 2026.12.1-beta.11

- Protection against receiver noise: at most 5 new devices offered per
  minute (warning in the log), devices without checksum (`SD_OOK_Extra`:
  GS558, Kidde) offered only after 2 messages within 10 minutes.
- Warning in the log when one message takes more than 50 ms in the event
  loop (helps to find hangs).

## 2026.12.1-beta.10

- Radio option *No event for undecodable messages* (default on): receiver
  noise no longer fills the event entity and the logbook; the last 25
  undecoded messages stay in the diagnostics.

## 2026.12.1-beta.9

- Network setup: several ports at once (`23,24,25,26` or `23-26`), one radio
  entry per port, all probed together.
- Take over devices from FHEM: upload `fhem.cfg` and the statefile, or paste
  lines of `fhem.cfg` or raw definitions (`list -r`, with `setstate`
  lines). Files no longer need to lie in the config folder; uploads are not
  kept.

## 2026.12.1-beta.8

- Radio options for all radios: `longids` (empty = each module's FHEM
  default; a change applies to new devices only, older devices keep their
  id) and `minsecs` (default 10 s: the same values of a device within this
  time do not update its entities; button presses are not affected; device
  option `minsecs` per device).
- LaCrosse: button *Battery replaced* (FHEM `replaceBatteryForSec`, 120 s);
  the device keeps its entities with the new sensor id.

## 2026.12.1-beta.7

Phase 8 of the port plan: more EU devices and smoke alarms (pysignalduino 0.7.0).

- Devices of the own protocols of pysignalduino: Ecowitt WS80/WS90/WS85/
  WH45/WH46/WH43/WN34/WN38/WH55, Bresser leakage and garden, LaCrosse
  TX31U-IT, TFA KlimaLogg and Marbella, CurrentCost, IKEA Sparsnäs, Oil
  Watchman, Danfoss CFR, Elero, TPMS, MAX!, Auriol, EMOS, Visonic, Honeywell
  ActivLink and the smoke alarms Hekatron Genius Plus X, HM-SEC-SD-2, Cavius,
  GS558 and Kidde (receive only, never sent to).
- New rfmodes in `set_cc1101` (Ecowitt_868, Hekatron_868, MAX_868, ...).
- Entities for CO2, PM1/PM4, soil moisture, water leaks, tamper, tire
  pressure, tank level distance, MAX! valve and target temperature.
- Brand icon in `custom_components/signalduino_hub/brand/` (HACS check): radio with the FHEM logo.
- Texts without `<...>` placeholders (hassfest refuses them as HTML).

## 2026.12.1-beta.6

Phase 7 of the port plan: moving from FHEM (pysignalduino 0.6.0).

- Config flow *Take over devices from FHEM*: reads `fhem.cfg` and the
  statefile from the config folder, offers the devices of the ported modules
  and adds the chosen ones with define, attributes, alias, room (as area) and
  readings (rolling codes and counters go on).
- The summary names the SIGNALduino radios of `fhem.cfg`, modules not ported
  yet and refused defines.

## 2026.12.1-beta.5

Phase 6 of the port plan: thermostats and meters (pysignalduino 0.5.0).

- Devices of FHT, CUL_FHTTK, WMBUS and IFB (Funkbus).
- New platform climate: FHT80b (target temperature, preset auto/manual, off).
- FHT valve, window, low temperature and battery as entities, the other FHT
  readings as disabled diagnostic entities. FHT and WMBUS get no buttons.
- WMBUS: `volume` as water/gas/volume meter, `energy`, each data block's value;
  device option `AESkey` for encrypted meters (checked like FHEM).
- Diagnostics leave out AES and KeeLoq keys (also those of phase 5 devices).
- Sensors read numbers with a percent sign (`35%`).

## 2026.12.1-beta.4

Phase 5 of the port plan: shutters and drives (pysignalduino 0.4.0).

- Devices of SOMFY, Dooya, SD_Rojaflex, SD_Keeloq, Siro, Fernotron and KOPP_FC.
- New platform cover: open, close, stop; with the FHEM drive time attributes
  also the position (estimated while moving, set position sends the stop on
  time; the module timers now also run when they are due, not only every 5 s).
- Writes of module timers are sent (the stop at the end of a move).
- Saved across restarts: SOMFY rolling code/enc key, KOPP_FC block counter,
  Fernotron toggle counters.
- Device options are checked like FHEM's `attr` (AttrFn of the module).
- Shutters get no switch; their remotes get the event *Button pressed*.

## 2026.12.1-beta.3

Phase 4 of the port plan: switches, remotes and doorbells (pysignalduino 0.3.0).

- Devices of IT, FS20, FS10, SD_UT, SD_GT, SD_BELL, SD_RSL, FLAMINGO,
  RFXX10REC and PCA301 with the logic of the FHEM modules.
- New platforms: switch (on/off), light (dimmers, nearest FHEM dim level),
  button (other commands, disabled next to a switch/light), event
  (*Button pressed* for remotes and doorbells).
- Config flow *Device*: add a device by the words of FHEM's define.
- Device option *Radio that sends* (automatic = radio that last received it).
- SD_UT: option *Model* for `unknown_please_select_model` devices.
- Admin action `send_command` (FHEM `set <device> <command>`).
- Smoke alarms (FLAMINGO) are receive only: nothing is ever sent to them.
- RFXX10REC and PCA301 are receive only.

## 2026.12.1-beta.2

Phase 3 of the port plan: the sensor modules (pysignalduino 0.2.0).

- Devices of SD_WS (41 protocols), SD_WS07, SD_WS09, SD_WS_Maverick, SD_AS,
  Hideki, OREGON, CUL_TCM97001, CUL_WS, CUL_TX, CUL_EM, LaCrosse and Revolt
  are decoded with the logic of the FHEM modules.
- New devices are offered once FHEM's autocreateThreshold is reached (most
  modules: 2 messages within 180 s); a message without values offers nothing.
- Device options: FHEM attributes (`name value` per line), including the words
  of FHEM's define (corr1..corr4, corr, minsecs, ...). Changing them reloads
  the device.
- Readings are saved (like FHEM's statefile) and restored after a restart.
- Module timers run every 5 s (SD_WS_Maverick sets a probe inactive).
- Readings get units and device classes (temperature, humidity, pressure, rain,
  wind, lux, UV, PM, voltage, current, power, energy, frequency, power factor;
  CUL_EM by model). Text numbers of FHEM ("23.5") become numbers. `state` and
  internal readings (DEVTYPE, counters, ...) are disabled diagnostics; hidden
  readings (`.lastenergy`) get no entity. Values of the same kind (battery and
  batteryState, temperature2, windGust) are named after their reading.
- Device diagnostics: attributes and readings.
- The "Unknown message" event only fires for modules that are not ported yet.

## 2026.12.1-beta.1

First version (Phase 2 of the port plan): the frame of the integration.

- Radios: config flow for network (ESP, telnet port) and USB, zeroconf
  (`_signalduino._tcp`, needs the SIGNALDuino firmware of steigerbalett with
  mDNS), reconfigure, options like the FHEM attributes (whitelist_IDs,
  blacklist_IDs, maxMuMsgRepeat, doubleMsgCheck_IDs, cc1101_frequency).
- One hub device per radio with connection, firmware, last RSSI, messages per
  minute, message count and CC1101 frequency (with bandwidth, rAmpl, sens,
  patable, rfmode as attributes).
- Event entity "Unknown message" per radio: messages a protocol decoded but no
  device module handles yet (`dmsg`), and raw messages no protocol decoded
  (`undecoded`). Every message is also fired as event `signalduino_hub_message`.
- The same transmission received by several radios is passed on only once.
- Device management: new devices are offered under discovered devices (add or
  ignore) or added automatically (option). Device values become sensors and
  binary sensors. The device modules themselves come with Phase 3.
- Services (admin only): `send_raw`, `send_msg`, `get`, `set_cc1101`.
- Diagnostics with firmware, CC1101, protocol list and the last messages.
