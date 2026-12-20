"""Signalduino Hub for HA: SIGNALduino radios without FHEM."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar, config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey
from pysignalduino import Protocols, devices

from .bus import MessageBus
from .const import (
    CONF_ADDRESS,
    CONF_ATTRIBUTES,
    CONF_DEFINITION,
    CONF_DEVICE_ID,
    CONF_DEVICE_LONGIDS,
    CONF_FHEM_ROOM,
    CONF_KIND,
    CONF_LONGIDS,
    CONF_MINSECS,
    CONF_MODULE,
    DOMAIN,
    KIND_DEVICE,
)
from .entity import device_device_info
from .hub import RadioHub
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

RADIO_PLATFORMS = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]
DEVICE_PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.EVENT,
    Platform.LIGHT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

BUS_KEY: HassKey[MessageBus] = HassKey(DOMAIN)
PROTOCOLS_KEY: HassKey[Protocols] = HassKey(f"{DOMAIN}_protocols")

type SignalduinoConfigEntry = ConfigEntry[RadioHub | None]


def get_bus(hass: HomeAssistant) -> MessageBus:
    bus = hass.data.get(BUS_KEY)
    if bus is None:
        bus = hass.data[BUS_KEY] = MessageBus(hass)
    return bus


def _load_library() -> Protocols:
    """In the executor: the protocol table (a 190 kB file) and the client modules with their data files."""
    devices.modules()
    return Protocols()


async def async_get_protocols(hass: HomeAssistant) -> Protocols:
    """The protocol table, read once; the client modules are imported with it (also for the config flow,
    which can run before the integration is set up)."""
    protocols = hass.data.get(PROTOCOLS_KEY)
    if protocols is None:
        protocols = hass.data[PROTOCOLS_KEY] = await hass.async_add_executor_job(_load_library)
    return protocols


@callback
def apply_bus_settings(hass: HomeAssistant) -> None:
    """longids and minsecs from the options of the radios (all radios carry the same values)."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if not is_device_entry(entry) and CONF_LONGIDS in entry.options:
            get_bus(hass).apply_settings(str(entry.options[CONF_LONGIDS]), entry.options.get(CONF_MINSECS))
            return


def is_device_entry(entry: ConfigEntry) -> bool:
    return entry.data.get(CONF_KIND) == KIND_DEVICE


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    # the client modules are imported on first use: not in the event loop
    await async_get_protocols(hass)
    bus = get_bus(hass)
    await bus.async_load()
    from .control import EVENT_MODULES

    bus.set_event_modules(frozenset(EVENT_MODULES))
    apply_bus_settings(hass)

    @callback
    def _stop(_event: Event) -> None:
        bus.async_shutdown()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop)
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SignalduinoConfigEntry) -> bool:
    get_bus(hass).async_start()
    if is_device_entry(entry):
        entry.runtime_data = None
        get_bus(hass).async_add_device(
            entry.data[CONF_DEVICE_ID],
            entry.data[CONF_MODULE],
            dict(entry.options.get(CONF_ATTRIBUTES, {})),
            entry.data.get(CONF_DEFINITION),
            longids=entry.data.get(CONF_DEVICE_LONGIDS, ""),  # older entries: longids was never set
            address=entry.data.get(CONF_ADDRESS),
        )
        _assign_fhem_room(hass, entry)
        await hass.config_entries.async_forward_entry_setups(entry, DEVICE_PLATFORMS)
        return True

    hub = RadioHub(hass, entry, get_bus(hass), await async_get_protocols(hass))
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, RADIO_PLATFORMS)
    await hub.async_start()
    return True


@callback
def _assign_fhem_room(hass: HomeAssistant, entry: SignalduinoConfigEntry) -> None:
    """A device taken over from FHEM: its FHEM room becomes the area (once, if it has none yet)."""
    room = entry.data.get(CONF_FHEM_ROOM)
    if room is None:
        return
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, **device_device_info(entry))
    if device.area_id is None and room:
        areas = ar.async_get(hass)
        area = areas.async_get_area_by_name(room) or areas.async_create(room)
        dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    hass.config_entries.async_update_entry(
        entry, data={key: value for key, value in entry.data.items() if key != CONF_FHEM_ROOM}
    )


async def async_unload_entry(hass: HomeAssistant, entry: SignalduinoConfigEntry) -> bool:
    if is_device_entry(entry):
        unloaded = await hass.config_entries.async_unload_platforms(entry, DEVICE_PLATFORMS)
    else:
        unloaded = await hass.config_entries.async_unload_platforms(entry, RADIO_PLATFORMS)
        hub = getattr(entry, "runtime_data", None)
        if unloaded and hub is not None:
            await hub.async_stop()
    if unloaded and not any(
        other.state is ConfigEntryState.LOADED
        for other in hass.config_entries.async_entries(DOMAIN)
        if other.entry_id != entry.entry_id
    ):
        get_bus(hass).async_shutdown()  # the last entry: no module timers without devices
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SignalduinoConfigEntry) -> None:
    if is_device_entry(entry):
        get_bus(hass).async_remove_device(entry.data[CONF_DEVICE_ID])
