"""Services: send_raw, send_msg, get, set_cc1101 (admin only)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
from pysignalduino import SendError, SignalduinoError
from pysignalduino.cc1101 import BANDWIDTHS, PATABLE, CC1101Error
import voluptuous as vol

from .const import CONF_KIND, DOMAIN, KIND_DEVICE
from .hub import RadioHub

SERVICE_SEND_RAW = "send_raw"
SERVICE_SEND_MSG = "send_msg"
SERVICE_GET = "get"
SERVICE_SET_CC1101 = "set_cc1101"

ATTR_COMMAND = "command"
ATTR_MESSAGE = "message"
ATTR_ARGUMENT = "argument"
ATTR_FREQUENCY = "frequency"
ATTR_BANDWIDTH = "bandwidth"
ATTR_RAMPL = "rampl"
ATTR_SENSITIVITY = "sensitivity"
ATTR_PATABLE = "patable"
ATTR_DATA_RATE = "data_rate"
ATTR_DEVIATION = "deviation"
ATTR_REGISTERS = "registers"
ATTR_RFMODE = "rfmode"
ATTR_TEMPORARY = "temporary"

GET_COMMANDS = ["version", "freeram", "uptime", "cmds", "ping", "config", "ccconf", "ccreg", "ccpatable"]

_ENTRY = {vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string}

SEND_RAW_SCHEMA = vol.Schema({**_ENTRY, vol.Required(ATTR_COMMAND): vol.All(cv.string, vol.Length(min=1, max=1000))})
SEND_MSG_SCHEMA = vol.Schema(
    {**_ENTRY, vol.Required(ATTR_MESSAGE): vol.All(cv.string, vol.Match(r"^P[0-9.]+#"), vol.Length(max=1000))}
)
GET_SCHEMA = vol.Schema(
    {**_ENTRY, vol.Required(ATTR_COMMAND): vol.In(GET_COMMANDS), vol.Optional(ATTR_ARGUMENT, default=""): cv.string}
)
SET_CC1101_SCHEMA = vol.Schema(
    {
        **_ENTRY,
        vol.Optional(ATTR_FREQUENCY): vol.All(vol.Coerce(float), vol.Range(min=300, max=928)),
        vol.Optional(ATTR_BANDWIDTH): vol.All(vol.Coerce(int), vol.In(BANDWIDTHS)),
        vol.Optional(ATTR_RAMPL): vol.All(vol.Coerce(int), vol.In([24, 27, 30, 33, 36, 38, 40, 42])),
        vol.Optional(ATTR_SENSITIVITY): vol.All(vol.Coerce(int), vol.In([4, 8, 12, 16])),
        vol.Optional(ATTR_PATABLE): vol.In(sorted(PATABLE[433])),
        vol.Optional(ATTR_DATA_RATE): vol.All(vol.Coerce(float), vol.Range(min=0.0247955, max=1621.83)),
        vol.Optional(ATTR_DEVIATION): vol.All(vol.Coerce(float), vol.Range(min=1.586914, max=380.859375)),
        vol.Optional(ATTR_REGISTERS): vol.All(cv.ensure_list, [vol.Match(r"^[0-9A-Fa-f]{4}$")]),
        vol.Optional(ATTR_RFMODE): cv.string,
        vol.Optional(ATTR_TEMPORARY, default=False): cv.boolean,
    }
)


def _hub(hass: HomeAssistant, call: ServiceCall) -> RadioHub:
    entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN or entry.data.get(CONF_KIND) == KIND_DEVICE:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_a_radio", translation_placeholders={"entry": entry_id}
        )
    if entry.state is not ConfigEntryState.LOADED or entry.runtime_data is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded", translation_placeholders={"entry": entry.title}
        )
    hub: RadioHub = entry.runtime_data
    if not hub.available:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="not_connected", translation_placeholders={"entry": entry.title}
        )
    return hub


def _error(err: Exception) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key="command_failed", translation_placeholders={"error": str(err)}
    )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def send_raw(call: ServiceCall) -> None:
        hub = _hub(hass, call)
        try:
            hub.sd.send_raw(call.data[ATTR_COMMAND])
        except SignalduinoError as err:
            raise _error(err) from err

    async def send_msg(call: ServiceCall) -> ServiceResponse:
        hub = _hub(hass, call)
        try:
            command = hub.sd.send_msg(call.data[ATTR_MESSAGE])
        except (SendError, SignalduinoError) as err:
            raise _error(err) from err
        return {"command": command}

    async def get(call: ServiceCall) -> ServiceResponse:
        hub = _hub(hass, call)
        try:
            result = await hub.sd.get(call.data[ATTR_COMMAND], call.data[ATTR_ARGUMENT])
        except SignalduinoError as err:
            raise _error(err) from err
        return {"result": result}

    async def set_cc1101(call: ServiceCall) -> ServiceResponse:
        hub = _hub(hass, call)
        sd = hub.sd
        data: dict[str, Any] = call.data
        result: dict[str, Any] = {}
        try:
            if ATTR_RFMODE in data:
                if data[ATTR_RFMODE] not in sd.rfmodes():
                    raise ServiceValidationError(
                        translation_domain=DOMAIN,
                        translation_key="unknown_rfmode",
                        translation_placeholders={"rfmode": data[ATTR_RFMODE], "rfmodes": ", ".join(sd.rfmodes())},
                    )
                sd.set_rfmode(data[ATTR_RFMODE], volatile=data[ATTR_TEMPORARY])
            if ATTR_REGISTERS in data:
                sd.set_cc1101_reg(data[ATTR_REGISTERS])
            if ATTR_FREQUENCY in data:
                result[ATTR_FREQUENCY] = sd.set_cc1101_freq(data[ATTR_FREQUENCY])
            if ATTR_BANDWIDTH in data:
                result[ATTR_BANDWIDTH] = await sd.set_cc1101_bwidth(data[ATTR_BANDWIDTH])
            if ATTR_DATA_RATE in data:
                await sd.set_cc1101_data_rate(data[ATTR_DATA_RATE])
            if ATTR_DEVIATION in data:
                result[ATTR_DEVIATION] = sd.set_cc1101_deviatn(data[ATTR_DEVIATION])
            if ATTR_RAMPL in data:
                sd.set_cc1101_rampl(data[ATTR_RAMPL])
            if ATTR_SENSITIVITY in data:
                sd.set_cc1101_sens(data[ATTR_SENSITIVITY])
            if ATTR_PATABLE in data:
                sd.set_cc1101_patable(data[ATTR_PATABLE])
        except (CC1101Error, SignalduinoError) as err:
            raise _error(err) from err
        return result

    async_register_admin_service(hass, DOMAIN, SERVICE_SEND_RAW, send_raw, SEND_RAW_SCHEMA)
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SEND_MSG, send_msg, SEND_MSG_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    async_register_admin_service(hass, DOMAIN, SERVICE_GET, get, GET_SCHEMA, supports_response=SupportsResponse.ONLY)
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_CC1101, set_cc1101, SET_CC1101_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
