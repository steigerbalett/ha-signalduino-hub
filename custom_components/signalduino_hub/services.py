"""Services: send_raw, send_msg, get, set_cc1101, send_command (admin only)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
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
SERVICE_SEND_COMMAND = "send_command"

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
ATTR_DEVICE_ID = "device_id"
ATTR_ARGUMENTS = "arguments"
ATTR_RADIO = "radio"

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


SEND_COMMAND_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_COMMAND): vol.All(cv.string, vol.Length(min=1, max=100)),
        vol.Optional(ATTR_ARGUMENTS, default=[]): vol.All(cv.ensure_list, [vol.All(cv.string, vol.Length(max=100))]),
        vol.Optional(ATTR_RADIO): cv.string,
    }
)


def _device_id(hass: HomeAssistant, device_registry_id: str) -> str:
    """Our device id (FHEM's name) of a Home Assistant device."""
    device = dr.async_get(hass).async_get(device_registry_id)
    ids = [ident for domain, ident in device.identifiers if domain == DOMAIN] if device is not None else []
    if not ids:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_device",
            translation_placeholders={"device": device_registry_id},
        )
    return ids[0]


def _hub(hass: HomeAssistant, call: ServiceCall) -> RadioHub:
    return _radio(hass, call.data[ATTR_CONFIG_ENTRY_ID])


def _radio(hass: HomeAssistant, entry_id: str) -> RadioHub:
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

    async def send_command(call: ServiceCall) -> ServiceResponse:
        from . import get_bus

        radio = None
        if ATTR_RADIO in call.data:
            radio = _radio(hass, call.data[ATTR_RADIO]).title
        sent = await get_bus(hass).async_send(
            _device_id(hass, call.data[ATTR_DEVICE_ID]), call.data[ATTR_COMMAND], call.data[ATTR_ARGUMENTS], radio
        )
        return {"commands": sent}

    async_register_admin_service(hass, DOMAIN, SERVICE_SEND_RAW, send_raw, SEND_RAW_SCHEMA)
    async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SEND_COMMAND,
        send_command,
        SEND_COMMAND_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SEND_MSG, send_msg, SEND_MSG_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    async_register_admin_service(hass, DOMAIN, SERVICE_GET, get, GET_SCHEMA, supports_response=SupportsResponse.ONLY)
    async_register_admin_service(
        hass, DOMAIN, SERVICE_SET_CC1101, set_cc1101, SET_CC1101_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
