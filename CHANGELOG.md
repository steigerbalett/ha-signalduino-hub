# Changelog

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
