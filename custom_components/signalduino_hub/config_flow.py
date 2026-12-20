"""Config flow: radios (TCP, USB, zeroconf) and devices (discovered by the bus)."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    SOURCE_INTEGRATION_DISCOVERY,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from pysignalduino import Signalduino, SignalduinoError, devices
from pysignalduino.devices import DeviceContext, DeviceError, sd_ut
from pysignalduino.fhem_import import FhemImport, read_fhem
import voluptuous as vol

from .const import (
    CONF_ATTRIBUTES,
    CONF_AUTO_ADD,
    CONF_BAUDRATE,
    CONF_BLACKLIST,
    CONF_CC1101_FREQUENCY,
    CONF_CONNECTION,
    CONF_DEFINITION,
    CONF_DEVICE_ID,
    CONF_DEVICE_LONGIDS,
    CONF_DOUBLE_MSG_CHECK_IDS,
    CONF_FHEM_CFG,
    CONF_FHEM_DEVICES,
    CONF_FHEM_ROOM,
    CONF_FHEM_STATEFILE,
    CONF_FHEM_TEXT,
    CONF_HIDE_UNDECODED,
    CONF_KIND,
    CONF_LONGIDS,
    CONF_MAX_MU_MSG_REPEAT,
    CONF_MINSECS,
    CONF_MODEL,
    CONF_MODULE,
    CONF_PROTOCOL,
    CONF_RADIO,
    CONF_SELECT_MODEL,
    CONF_SEND_RADIO,
    CONF_SERIAL_PORT,
    CONF_VALUES,
    CONF_WHITELIST,
    CONNECT_TIMEOUT,
    CONNECTION_SERIAL,
    CONNECTION_TCP,
    DEFAULT_AUTO_ADD,
    DEFAULT_BAUDRATE,
    DEFAULT_CC1101_FREQUENCY,
    DEFAULT_HIDE_UNDECODED,
    DEFAULT_MAX_MU_MSG_REPEAT,
    DEFAULT_TCP_PORT,
    DOMAIN,
    KIND_DEVICE,
    KIND_RADIO,
    LONGID_MODULES,
    MAX_PORTS,
)
from .hub import transport_from_data

_LOGGER = logging.getLogger(__name__)

SEND_RADIO_AUTO = "auto"  # the radio that heard the device last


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


TCP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=str(DEFAULT_TCP_PORT)): str,
    }
)


def parse_ports(text: str) -> list[int]:
    """ "23", "23,24,25,26", "23-26" or "23, 231-233": the ports in order, each once. Raises ValueError."""
    ports: list[int] = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        low, _, high = part.partition("-")
        first, last = int(low), int(high or low)
        if not 1 <= first <= last <= 65535 or last - first >= MAX_PORTS:
            raise ValueError(part)
        ports += [port for port in range(first, last + 1) if port not in ports]
    if not ports or len(ports) > MAX_PORTS:
        raise ValueError(text)
    return ports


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
        self._fhem: FhemImport | None = None
        self._failed_ports = ""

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
        return self.async_show_menu(step_id="user", menu_options=["tcp", "serial", "device_add", "fhem_import"])

    async def _async_create_radio(self, data: dict[str, Any], title: str) -> ConfigFlowResult:
        return self.async_create_entry(title=title, data={CONF_KIND: KIND_RADIO, **data})

    async def async_step_tcp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """One or several ports of a SIGNALduino ("23,24,25,26" or "23-26": one radio entry each)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            try:
                ports = parse_ports(str(user_input[CONF_PORT]))
            except ValueError:
                errors[CONF_PORT] = "invalid_ports"
            else:
                configured = {
                    (entry.data.get(CONF_HOST), entry.data.get(CONF_PORT))
                    for entry in self._async_current_entries(include_ignore=False)
                }
                ports = [port for port in ports if (host, port) not in configured]
                if not ports:
                    return self.async_abort(reason="already_configured")
                await self.async_set_unique_id(f"{host}:{ports[0]}".lower())
                self._abort_if_unique_id_configured()
                datas = [{CONF_CONNECTION: CONNECTION_TCP, CONF_HOST: host, CONF_PORT: port} for port in ports]
                results = await asyncio.gather(
                    *(async_probe(self.hass, data) for data in datas), return_exceptions=True
                )
                failed = [
                    str(data[CONF_PORT])
                    for data, result in zip(datas, results, strict=True)
                    if isinstance(result, BaseException)
                ]
                if failed:
                    errors["base"] = "cannot_connect_ports"
                    self._failed_ports = ", ".join(failed)
                else:
                    for data in datas[1:]:  # the other ports: one entry each, already probed
                        await self.hass.config_entries.flow.async_init(
                            DOMAIN, context={"source": SOURCE_IMPORT}, data={CONF_KIND: KIND_RADIO, **data}
                        )
                    first = datas[0]
                    return await self._async_create_radio(first, f"SIGNALduino {host}:{first[CONF_PORT]}")
        return self.async_show_form(
            step_id="tcp",
            data_schema=self.add_suggested_values_to_schema(TCP_SCHEMA, user_input or {}),
            errors=errors,
            description_placeholders={"ports": self._failed_ports},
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

    async def async_step_device_add(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A device by its FHEM define, for switches that only receive (nothing to discover)."""
        from . import async_get_protocols

        await async_get_protocols(self.hass)  # imports the client modules in the executor (first setup)
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            module = user_input[CONF_MODULE]
            definition = " ".join(str(user_input[CONF_DEFINITION]).split())
            try:
                record = devices.define(DeviceContext(), module, definition)
            except DeviceError as err:
                errors[CONF_DEFINITION] = "invalid_definition"
                placeholders["error"] = str(err)
            else:
                await self.async_set_unique_id(record.device_id)
                self._abort_if_unique_id_configured()
                self._discovered = {
                    CONF_DEVICE_ID: record.device_id,
                    CONF_MODULE: module,
                    CONF_MODEL: str(record.attr("model") or module),
                    CONF_PROTOCOL: "",
                    CONF_DEFINITION: definition,
                }
                return self._async_create_device()
        modules = [m for m in devices.modules() if devices.can_send(m)]
        schema = vol.Schema(
            {
                vol.Required(CONF_MODULE): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=modules, mode=selector.SelectSelectorMode.DROPDOWN)
                ),
                vol.Required(CONF_DEFINITION): str,
            }
        )
        return self.async_show_form(
            step_id="device_add",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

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

    # -- take over from FHEM ------------------------------------------------

    async def async_step_fhem_import(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """fhem.cfg and the statefile as uploaded files, or pasted text (fhem.cfg, raw definitions)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._fhem = await self.hass.async_add_executor_job(
                    _read_fhem_input,
                    self.hass,
                    user_input.get(CONF_FHEM_CFG),
                    user_input.get(CONF_FHEM_STATEFILE),
                    user_input.get(CONF_FHEM_TEXT) or "",
                )
            except LookupError:
                errors["base"] = "fhem_nothing_given"
            except (OSError, UnicodeError, ValueError):
                errors["base"] = "file_not_readable"
            else:
                if not self._new_fhem_devices():
                    return self._fhem_summary([], "fhem_nothing_new")
                return await self.async_step_fhem_select()
        schema = vol.Schema(
            {
                vol.Optional(CONF_FHEM_CFG): selector.FileSelector(selector.FileSelectorConfig(accept=".cfg,.txt")),
                vol.Optional(CONF_FHEM_STATEFILE): selector.FileSelector(
                    selector.FileSelectorConfig(accept=".save,.txt")
                ),
                vol.Optional(CONF_FHEM_TEXT): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            }
        )
        return self.async_show_form(step_id="fhem_import", data_schema=schema, errors=errors)

    def _new_fhem_devices(self) -> list[Any]:
        assert self._fhem is not None
        known = {entry.unique_id for entry in self._async_current_entries(include_ignore=False)}
        return [device for device in self._fhem.devices if device.device_id not in known]

    async def async_step_fhem_select(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the devices to take over; each becomes a device entry with its FHEM readings."""
        new = {device.device_id: device for device in self._new_fhem_devices()}
        if user_input is not None:
            chosen = [new[device_id] for device_id in user_input[CONF_FHEM_DEVICES] if device_id in new]
            from . import get_bus

            bus = get_bus(self.hass)
            for device in chosen:
                bus.async_import_readings(device.device_id, device.module, device.readings)
                await self.hass.config_entries.flow.async_init(
                    DOMAIN,
                    context={"source": SOURCE_IMPORT},
                    data={
                        CONF_KIND: KIND_DEVICE,
                        CONF_DEVICE_ID: device.device_id,
                        CONF_MODULE: device.module,
                        CONF_MODEL: device.model,
                        CONF_PROTOCOL: "",
                        CONF_DEFINITION: device.definition,
                        CONF_ATTRIBUTES: device.attributes,
                        CONF_FHEM_ROOM: device.room,
                        CONF_NAME: device.alias or device.name,
                    },
                )
            return self._fhem_summary(chosen, "fhem_import_done")
        options = [
            selector.SelectOptionDict(value=device_id, label=f"{d.name} ({d.module} {d.device_id}, {d.model})")
            for device_id, d in new.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_FHEM_DEVICES, default=list(new)): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options, multiple=True)
                ),
            }
        )
        return self.async_show_form(step_id="fhem_select", data_schema=schema)

    def _fhem_summary(self, chosen: list[Any], reason: str) -> ConfigFlowResult:
        assert self._fhem is not None
        fhem = self._fhem
        return self.async_abort(
            reason=reason,
            description_placeholders={
                "count": str(len(chosen)),
                "radios": ", ".join(f"{r.name} ({r.definition})" for r in fhem.radios) or "-",
                "not_ported": ", ".join(f"{d.name} ({d.module})" for d in fhem.not_ported) or "-",
                "errors": "; ".join(fhem.errors) or "-",
            },
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """A device taken over from FHEM (fhem_select step) or a further port of the tcp step."""
        if import_data.get(CONF_KIND) == KIND_RADIO and import_data.get(CONF_CONNECTION) == CONNECTION_TCP:
            host, port = import_data[CONF_HOST], int(import_data[CONF_PORT])
            await self.async_set_unique_id(f"{host}:{port}".lower())
            self._abort_if_unique_id_configured()
            self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
            data = {CONF_CONNECTION: CONNECTION_TCP, CONF_HOST: host, CONF_PORT: port}
            return await self._async_create_radio(data, f"SIGNALduino {host}:{port}")
        if import_data.get(CONF_KIND) != KIND_DEVICE:
            return self.async_abort(reason="not_supported")
        await self.async_set_unique_id(import_data[CONF_DEVICE_ID])
        self._abort_if_unique_id_configured()
        data = {key: value for key, value in import_data.items() if key not in (CONF_ATTRIBUTES, CONF_NAME)}
        data[CONF_VALUES] = {}
        data.update(self._longids(data[CONF_MODULE]))
        if not data.get(CONF_FHEM_ROOM):
            data.pop(CONF_FHEM_ROOM, None)
        return self.async_create_entry(
            title=import_data[CONF_NAME], data=data, options={CONF_ATTRIBUTES: dict(import_data[CONF_ATTRIBUTES])}
        )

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
                CONF_DEFINITION: info.get(CONF_DEFINITION),
                **self._longids(info[CONF_MODULE]),
            },
        )

    def _longids(self, module: str) -> dict[str, str]:
        """The longids a device is created with (a later change of the option applies to new devices only)."""
        if module not in LONGID_MODULES:
            return {}
        from . import get_bus

        return {CONF_DEVICE_LONGIDS: get_bus(self.hass).longids}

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


def _uploaded_text(hass: HomeAssistant, file_id: str | None) -> str:
    """In the executor: the text of an uploaded file (file_upload deletes it afterwards)."""
    if not file_id:
        return ""
    with process_uploaded_file(hass, file_id) as path:
        return path.read_text(encoding="utf-8", errors="replace")


def _read_fhem_input(hass: HomeAssistant, cfg_id: str | None, state_id: str | None, text: str) -> FhemImport:
    """In the executor: uploaded fhem.cfg / fhem.save and pasted text (define, attr and setstate lines,
    as FHEM's fhem.cfg or the raw definition of a device, list -r). Raises LookupError if all are empty."""
    cfg = _uploaded_text(hass, cfg_id)
    statefile = _uploaded_text(hass, state_id)
    if not (cfg.strip() or statefile.strip() or text.strip()):
        raise LookupError
    # pasted raw definitions carry their setstate lines: the same text is both
    return read_fhem("\n".join((cfg, text)), "\n".join((statefile, text)))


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
        from . import get_bus

        if user_input is not None:
            user_input[CONF_LONGIDS] = str(user_input.get(CONF_LONGIDS, "")).strip()
            shared = {CONF_LONGIDS: user_input[CONF_LONGIDS], CONF_MINSECS: user_input[CONF_MINSECS]}
            for other in self.hass.config_entries.async_entries(DOMAIN):  # the same in every radio
                if other.entry_id != self.config_entry.entry_id and other.data.get(CONF_KIND) != KIND_DEVICE:
                    self.hass.config_entries.async_update_entry(other, options={**other.options, **shared})
            result = self.async_create_entry(data=user_input)
            get_bus(self.hass).apply_settings(user_input[CONF_LONGIDS], user_input[CONF_MINSECS])
            return result
        options = self.config_entry.options
        bus = get_bus(self.hass)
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
                vol.Required(
                    CONF_HIDE_UNDECODED, default=options.get(CONF_HIDE_UNDECODED, DEFAULT_HIDE_UNDECODED)
                ): bool,
                # for all radios (the devices are shared)
                vol.Optional(CONF_LONGIDS, default=bus.longids): str,
                vol.Required(CONF_MINSECS, default=bus.minsecs): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=3600, step=1, unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        from . import get_bus

        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        entry = self.config_entry
        module = entry.data[CONF_MODULE]
        bus = get_bus(self.hass)
        models = self._selectable_models(bus.context, entry)
        if user_input is not None:
            try:
                attributes = parse_attributes(user_input.get(CONF_ATTRIBUTES, ""))
            except ValueError:
                errors[CONF_ATTRIBUTES] = "invalid_attribute"
            else:
                try:
                    # the module's AttrFn checks (drive times of a shutter, ...)
                    attributes = devices.check_attributes(bus.context, entry.data[CONF_DEVICE_ID], attributes)
                except DeviceError as err:
                    errors[CONF_ATTRIBUTES] = "invalid_definition"
                    placeholders["error"] = str(err)
            if not errors:
                if model := user_input.get(CONF_SELECT_MODEL):
                    try:
                        new = sd_ut.select_model(bus.context, entry.data[CONF_DEVICE_ID], model)
                    except DeviceError as err:
                        errors[CONF_SELECT_MODEL] = "invalid_definition"
                        placeholders["error"] = str(err)
                    else:
                        self._offer(new.device_id, model, str(new.internals.get("DEF", "")))
                if not errors:
                    options = {**entry.options, CONF_ATTRIBUTES: attributes}
                    radio = user_input.get(CONF_SEND_RADIO, SEND_RADIO_AUTO)
                    options[CONF_SEND_RADIO] = "" if radio == SEND_RADIO_AUTO else radio
                    return self.async_create_entry(data=options)
        fields: dict[Any, Any] = {
            vol.Optional(
                CONF_ATTRIBUTES, default=format_attributes(dict(entry.options.get(CONF_ATTRIBUTES, {})))
            ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
        }
        if devices.can_send(module):
            radios = sorted(e.title for e in self.hass.config_entries.async_entries(DOMAIN) if not _is_device(e))
            current = entry.options.get(CONF_SEND_RADIO) or SEND_RADIO_AUTO
            fields[vol.Optional(CONF_SEND_RADIO, default=current)] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[SEND_RADIO_AUTO, *radios],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key=CONF_SEND_RADIO,
                )
            )
        if models:
            fields[vol.Optional(CONF_SELECT_MODEL)] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=models, mode=selector.SelectSelectorMode.DROPDOWN)
            )
        placeholders.update(module=module, define_params=", ".join(devices.define_params(module)) or "-")
        return self.async_show_form(
            step_id="device", data_schema=vol.Schema(fields), errors=errors, description_placeholders=placeholders
        )

    @staticmethod
    def _selectable_models(context: DeviceContext, entry: ConfigEntry) -> list[str]:
        """SD_UT device unknown_please_select_model: the models that fit its last message."""
        if entry.data[CONF_MODULE] != sd_ut.MODULE or entry.data[CONF_DEVICE_ID] != sd_ut.UNKNOWN:
            return []
        record = context.get(sd_ut.UNKNOWN)
        last = str(record.internals.get("lastMSG", "")) if record is not None else ""
        if not last or last == "no data":
            return []
        return sorted(
            name
            for name, entry_ in sd_ut.models().items()
            if name != "unknown" and len(last) in entry_.get("hex_length", [])
        )

    def _offer(self, device_id: str, model: str, definition: str) -> None:
        """The device of the chosen model: added at once (the user asked for it)."""
        self.hass.async_create_task(
            self.hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": SOURCE_INTEGRATION_DISCOVERY},
                data={
                    CONF_KIND: KIND_DEVICE,
                    CONF_DEVICE_ID: device_id,
                    CONF_MODULE: sd_ut.MODULE,
                    CONF_MODEL: model,
                    CONF_PROTOCOL: self.config_entry.data.get(CONF_PROTOCOL, ""),
                    "auto_add": True,
                    "values": {},
                    CONF_DEFINITION: definition,
                },
            ),
            eager_start=True,
        )


def _is_device(entry: ConfigEntry) -> bool:
    return entry.data.get(CONF_KIND) == KIND_DEVICE
