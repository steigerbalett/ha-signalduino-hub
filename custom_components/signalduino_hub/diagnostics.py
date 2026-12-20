"""Diagnostics download: connection, firmware, CC1101, last messages."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
import pysignalduino
from pysignalduino import devices

from . import SignalduinoConfigEntry, get_bus
from .const import CONF_DEVICE_ID, CONF_SERIAL_PORT

TO_REDACT = {CONF_HOST, CONF_SERIAL_PORT}
# device attributes and readings that are keys: WMBUS AES key, the KeeLoq manufacturer keys,
# the rolling code of a SOMFY remote that Home Assistant emulates
SECRET_ATTRIBUTES = {"AESkey", "MasterLSB", "MasterMSB", "KeeLoq_NLF", "enc_key", "rolling_code"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: SignalduinoConfigEntry) -> dict[str, Any]:
    result: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), SECRET_ATTRIBUTES),
        },
        "library": {
            "pysignalduino": pysignalduino.__version__,
            "device_modules": devices.modules(),
        },
    }
    hub = entry.runtime_data
    if hub is None:  # a device entry: FHEM's "list <device>"
        result["device"] = async_redact_data(get_bus(hass).device_values(entry.data[CONF_DEVICE_ID]), SECRET_ATTRIBUTES)
        return result
    sd = hub.sd
    info = asdict(sd.info)
    result["radio"] = {
        "state": str(sd.state),
        "info": info,
        "received": hub.received,
        "also_received_by_other_radio": hub.duplicates,
        "messages_per_minute": hub.messages_per_minute(),
        "protocols": {
            "version": sd.protocols.get_protocol_version(),
            "source": sd.protocols.source,
            "ids_ms": len(sd.parser.id_lists.ms),
            "ids_mu": len(sd.parser.id_lists.mu),
            "ids_mc": len(sd.parser.id_lists.mc),
            "ids_mn": len(sd.parser.id_lists.mn),
        },
        # raw messages no protocol decoded: these help to add new protocols
        "undecoded_messages": list(sd.parser.unknown_messages),
    }
    result["recent_messages"] = [m for m in get_bus(hass).recent if m["radio"] == entry.title]
    return result
