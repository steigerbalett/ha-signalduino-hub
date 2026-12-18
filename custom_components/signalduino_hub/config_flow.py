"""Config flow: radios (TCP, USB, zeroconf) and devices (discovered by the bus)."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from pysignalduino import Signalduino, SignalduinoError, devices
import voluptuous as vol

from .const import (
    CONF_ATTRIBUTES,
    CONF_AUTO_ADD,
    CONF_BAUDRATE,
    CONF_BLACKLIST,
    CONF_CC1101_FREQUENCY,
    CONF_CONNECTION,
    CONF_DEVICE_ID,
    CONF_DOUBLE_MSG_CHECK_IDS,
    CONF_KIND,
    CONF_MAX_MU_MSG_REPEAT,
    CONF_MODEL,
    CONF_MODULE,
    CONF_PROTOCOL,
    CONF_RADIO,
    CONF_SERIAL_PORT,
    CONF_VALUES,
    CONF_WHITELIST,
    CONNECT_TIMEOUT,
    CONNECTION_SERIAL,
    CONNECTION_TCP,
    DEFAULT_AUTO_ADD,
    DEFAULT_BAUDRATE,
    DEFAULT_CC1101_FREQUENCY,
    DEFAULT_MAX_MU_MSG_REPEAT,
    DEFAULT_TCP_PORT,
    DOMAIN,
    KIND_DEVICE,
    KIND_RADIO,
)
from .hub import transport_from_data

_LOGGER = logging.getLogger(__name__)


class CannotConnect(Exception):
    """No SIGNALduino answered."""


async def async_probe(hass: HomeAssistant, data: dict[str, Any]) -> str:
    """Connect, wait for the version answer, disconnect. Returns the firmware version."""
    from . import async_get_protocols

    sd = Signalduino(transport_from_data(data), name="probe", protocols=await async_get_protocols(hass))
    sd.RECONNECT_DELAY = 1.0
    await sd.start()
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT):
            await sd.wait_initialized()
    except (TimeoutError, OSError, SignalduinoError) as err:
        raise CannotConnect from err
    finally:
        await sd.stop()
    return sd.info.version or ""


def _tcp_schema(host: str = "", port: int = DEFAULT_TCP_PORT) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=host): str,
            vol.Required(CONF_PORT, default=port): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        }
    )


SERIAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SERIAL_PORT): selector.SerialPortSelector(),
        vol.Required(CONF_BAUDRATE, default=DEFAULT_BAUDRATE): vol.All(vol.Coerce(int), vol.Range(min=1200)),
    }
)


class SignalduinoHubConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a radio (one SIGNALduino connection) or a device."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SignalduinoHubOptionsFlow:
        return SignalduinoHubOptionsFlow()

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: ConfigEntry) -> bool:
        return True

    # -- radios ----------------------------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["tcp", "serial"])

    async def _async_create_radio(self, data: dict[str, Any], title: str) -> ConfigFlowResult:
        return self.async_create_entry(title=title, data={CONF_KIND: KIND_RADIO, **data})

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_CONNECTION: CONNECTION_TCP, CONF_HOST: user_input[CONF_HOST], CONF_PORT: user_input[CONF_PORT]}
            await self.async_set_unique_id(f"{data[CONF_HOST]}:{data[CONF_PORT]}".lower())
            self._abort_if_unique_id_configured()
            self._async_abort_entries_match({CONF_HOST: data[CONF_HOST], CONF_PORT: data[CONF_PORT]})
            try:
                await async_probe(self.hass, data)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                return await self._async_create_radio(data, f"SIGNALduino {data[CONF_HOST]}:{data[CONF_PORT]}")
        return self.async_show_form(
            step_id="tcp",
            data_schema=self.add_suggested_values_to_schema(_tcp_schema(), user_input or {}),
            errors=errors,
        )

    async def async_step_serial(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {
                CONF_CONNECTION: CONNECTION_SERIAL,
                CONF_SERIAL_PORT: user_input[CONF_SERIAL_PORT],
                CONF_BAUDRATE: user_input[CONF_BAUDRATE],
            }
            await self.async_set_unique_id(data[CONF_SERIAL_PORT])
            self._abort_if_unique_id_configured()
            try:
                await async_probe(self.hass, data)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                return await self._async_create_radio(data, f"SIGNALduino {data[CONF_SERIAL_PORT]}")
        return self.async_show_form(
            step_id="serial",
            data_schema=self.add_suggested_values_to_schema(SERIAL_SCHEMA, user_input or {}),
            errors=errors,
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        props = discovery_info.properties
        host_name = discovery_info.hostname.removesuffix(".").removesuffix(".local")
        radio = str(props.get(CONF_RADIO, "1"))
        host = str(discovery_info.ip_address)
        port = discovery_info.port or DEFAULT_TCP_PORT
        await self.async_set_unique_id(f"{host_name}-{radio}".lower())
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})
        # a radio added by hand with its IP address
        self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
        name = str(props.get(CONF_NAME) or f"Modul {radio}")
        self._discovered = {
            CONF_CONNECTION: CONNECTION_TCP,
            CONF_HOST: host,
            CONF_PORT: port,
            CONF_RADIO: radio,
            CONF_NAME: f"{host_name.upper()} {name}",
        }
        self.context["title_placeholders"] = {"name": self._discovered[CONF_NAME]}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {k: v for k, v in self._discovered.items() if k != CONF_NAME}
            try:
                await async_probe(self.hass, data)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                return await self._async_create_radio(data, self._discovered[CONF_NAME])
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={
                "name": self._discovered[CONF_NAME],
                "host": f"{self._discovered[CONF_HOST]}:{self._discovered[CONF_PORT]}",
            },
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        if entry.data.get(CONF_KIND) == KIND_DEVICE:
            return self.async_abort(reason="not_supported")
        serial = entry.data.get(CONF_CONNECTION) == CONNECTION_SERIAL
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            try:
                await async_probe(self.hass, data)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data=data)
        schema = SERIAL_SCHEMA if serial else _tcp_schema()
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or dict(entry.data)),
            errors=errors,
        )

    # -- devices ---------------------------------------------------------

    async def async_step_integration_discovery(self, discovery_info: dict[str, Any]) -> ConfigFlowResult:
        """A radio received a device that has no entry: offer it, or add it if auto add is on."""
        if discovery_info.get(CONF_KIND) != KIND_DEVICE:
            return self.async_abort(reason="not_supported")
        device_id = discovery_info[CONF_DEVICE_ID]
        await self.async_set_unique_id(device_id)
        self._abort_if_unique_id_configured()
        self._discovered = discovery_info
        self.context["title_placeholders"] = {"name": f"{discovery_info[CONF_MODEL]} {device_id}"}
        if discovery_info.get("auto_add"):
            return self._async_create_device()
        return await self.async_step_device_confirm()

    def _async_create_device(self) -> ConfigFlowResult:
        info = self._discovered
        return self.async_create_entry(
            title=f"{info[CONF_MODEL]} {info[CONF_DEVICE_ID]}",
            data={
                CONF_KIND: KIND_DEVICE,
                CONF_DEVICE_ID: info[CONF_DEVICE_ID],
                CONF_MODULE: info[CONF_MODULE],
                CONF_MODEL: info[CONF_MODEL],
                CONF_PROTOCOL: info[CONF_PROTOCOL],
                CONF_VALUES: dict(info.get("values") or {}),
            },
        )

    async def async_step_device_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._async_create_device()
        info = self._discovered
        return self.async_show_form(
            step_id="device_confirm",
            description_placeholders={
                "device_id": info[CONF_DEVICE_ID],
                "model": info[CONF_MODEL],
                "module": info[CONF_MODULE],
                "protocol": info[CONF_PROTOCOL],
                "values": ", ".join(sorted(info.get("values") or {})) or "-",
            },
        )


_ATTRIBUTE_NAME = re.compile(r"[A-Za-z0-9_.-]+")


def parse_attributes(text: str) -> dict[str, str]:
    """``name value`` per line, like FHEM's ``attr <device> name value``. Raises ValueError."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, value = line.partition(" ")
        if not _ATTRIBUTE_NAME.fullmatch(name) or not value.strip():
            raise ValueError(line)
        result[name] = value.strip()
    return result


def format_attributes(attributes: dict[str, str]) -> str:
    return "\n".join(f"{name} {value}" for name, value in attributes.items())


class SignalduinoHubOptionsFlow(OptionsFlowWithReload):
    """FHEM attributes of a radio or of a device."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self.config_entry.data.get(CONF_KIND) == KIND_DEVICE:
            return await self.async_step_device()
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(CONF_WHITELIST, default=options.get(CONF_WHITELIST, "")): str,
                vol.Optional(CONF_BLACKLIST, default=options.get(CONF_BLACKLIST, "")): str,
                vol.Required(
                    CONF_MAX_MU_MSG_REPEAT, default=options.get(CONF_MAX_MU_MSG_REPEAT, DEFAULT_MAX_MU_MSG_REPEAT)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=1, max=99, mode=selector.NumberSelectorMode.BOX)
                ),
                vol.Optional(CONF_DOUBLE_MSG_CHECK_IDS, default=options.get(CONF_DOUBLE_MSG_CHECK_IDS, "")): str,
                vol.Required(
                    CONF_CC1101_FREQUENCY, default=options.get(CONF_CC1101_FREQUENCY, DEFAULT_CC1101_FREQUENCY)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=300, max=928, step=0.001, unit_of_measurement="MHz", mode=selector.NumberSelectorMode.BOX
                    )
                ),
                vol.Required(CONF_AUTO_ADD, default=options.get(CONF_AUTO_ADD, DEFAULT_AUTO_ADD)): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self.config_entry
        if user_input is not None:
            try:
                attributes = parse_attributes(user_input.get(CONF_ATTRIBUTES, ""))
            except ValueError:
                errors[CONF_ATTRIBUTES] = "invalid_attribute"
            else:
                return self.async_create_entry(data={**entry.options, CONF_ATTRIBUTES: attributes})
        module = entry.data[CONF_MODULE]
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ATTRIBUTES, default=format_attributes(dict(entry.options.get(CONF_ATTRIBUTES, {})))
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            }
        )
        return self.async_show_form(
            step_id="device",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "module": module,
                "define_params": ", ".join(devices.define_params(module)) or "-",
            },
        )
