"""Constants of Signalduino Hub for HA."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "signalduino_hub"

# entry.data
CONF_KIND: Final = "kind"
KIND_RADIO: Final = "radio"
KIND_DEVICE: Final = "device"
CONF_CONNECTION: Final = "connection"
CONNECTION_TCP: Final = "tcp"
CONNECTION_SERIAL: Final = "serial"
CONF_SERIAL_PORT: Final = "serial_port"
CONF_BAUDRATE: Final = "baudrate"
CONF_RADIO: Final = "radio"  # radio number of a multi-radio ESP (TXT record), 1..4
CONF_DEVICE_ID: Final = "device_id"
CONF_MODULE: Final = "module"
CONF_MODEL: Final = "model"
CONF_PROTOCOL: Final = "protocol"
CONF_VALUES: Final = "values"  # value name -> unit, seen so far (entities are created from it)
# entry.options of a device: FHEM attributes ("corr1" -> "0.5"), incl. the words of FHEM's define
CONF_ATTRIBUTES: Final = "attributes"
# entry.data of a device: FHEM's define after the module name ("F0FFFFFF0F 0F F0"), for modules that send
CONF_DEFINITION: Final = "definition"
# entry.options of a device: the radio that sends (title); empty = the radio that heard the device last
CONF_SEND_RADIO: Final = "send_radio"
# options flow of the SD_UT device unknown_please_select_model: FHEM's attr model
CONF_SELECT_MODEL: Final = "select_model"
# entry.data of a device taken over from FHEM: its FHEM room, becomes the area once (then removed)
CONF_FHEM_ROOM: Final = "fhem_room"
# fhem_import step of the config flow: uploaded files (file_upload ids) or pasted text
CONF_FHEM_CFG: Final = "fhem_cfg"
CONF_FHEM_STATEFILE: Final = "fhem_statefile"
CONF_FHEM_TEXT: Final = "fhem_text"
CONF_FHEM_DEVICES: Final = "devices"

# entry.options of a radio (FHEM attributes)
CONF_WHITELIST: Final = "whitelist"
CONF_BLACKLIST: Final = "blacklist"
CONF_MAX_MU_MSG_REPEAT: Final = "max_mu_msg_repeat"
CONF_DOUBLE_MSG_CHECK_IDS: Final = "double_msg_check_ids"
CONF_CC1101_FREQUENCY: Final = "cc1101_frequency"
CONF_AUTO_ADD: Final = "auto_add_devices"
# no event "unknown message" for messages no protocol decodes (noise); they stay in the diagnostics
CONF_HIDE_UNDECODED: Final = "hide_undecoded"
# entry.options of every radio, the same in all of them (the devices are shared by all radios):
# FHEM's IO attributes longids ("" = not set, each module's default) and minsecs (seconds)
CONF_LONGIDS: Final = "longids"
CONF_MINSECS: Final = "minsecs"
# entry.data of a device of a module that uses longids: the longids it was created with
CONF_DEVICE_LONGIDS: Final = "longids"
# entry.data of a LaCrosse device: the sensor id after a battery change (FHEM changes the DEF)
CONF_ADDRESS: Final = "address"

DEFAULT_TCP_PORT: Final = 23
DEFAULT_BAUDRATE: Final = 57600
DEFAULT_MAX_MU_MSG_REPEAT: Final = 4
DEFAULT_CC1101_FREQUENCY: Final = 433.92
DEFAULT_AUTO_ADD: Final = False
DEFAULT_HIDE_UNDECODED: Final = True
DEFAULT_LONGIDS: Final = ""
DEFAULT_MINSECS: Final = 10
# modules whose device ids depend on longids
LONGID_MODULES: Final = frozenset({"SD_WS", "SD_WS07", "SD_WS09", "Hideki", "OREGON", "CUL_TCM97001"})
# LaCrosse: button "battery replaced" accepts a new sensor id for so many seconds
REPLACE_BATTERY_SECONDS: Final = 120

CONNECT_TIMEOUT: Final = 20.0
MAX_PORTS: Final = 16  # ports of one SIGNALduino set up at once (the ESP32 fork has 4 radios: 23-26)
TIMER_INTERVAL: Final = timedelta(seconds=5)  # module timers (Maverick inactivity, ...)
STORAGE_KEY: Final = f"{DOMAIN}.devices"  # readings of the devices, like FHEM's statefile
STORAGE_VERSION: Final = 1
# protection against noise: at most so many new devices offered per minute (more = noise of the receiver)
OFFER_LIMIT: Final = 5
OFFER_WINDOW: Final = 60.0
# modules whose packets have no checksum: offer a new device only after so many messages within so many seconds
WEAK_CHECK_THRESHOLD: Final = {"SD_OOK_Extra": (2, 600)}
# a message that takes longer than this in the event loop is logged (seconds)
SLOW_MESSAGE: Final = 0.05
# the same dmsg from another radio within this time is the same transmission
CROSS_RADIO_WINDOW: Final = 2.0

EVENT_MESSAGE: Final = "signalduino_hub_message"
SIGNAL_RADIO_UPDATE: Final = "signalduino_hub_radio_update_{}"
SIGNAL_DEVICE_MESSAGE: Final = "signalduino_hub_device_{}"

MANUFACTURER: Final = "RFD-FHEM"
