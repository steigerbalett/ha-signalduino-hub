"""Base entities."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from pysignalduino import __version__ as LIB_VERSION

from .const import CONF_DEVICE_ID, CONF_MODEL, CONF_MODULE, CONF_PROTOCOL, DOMAIN, MANUFACTURER
from .hub import RadioHub


def radio_device_info(hub: RadioHub) -> DeviceInfo:
    info = hub.sd.info
    model = "SIGNALduino"
    if info.cc1101_available:
        model += " CC1101"
    return DeviceInfo(
        identifiers={(DOMAIN, hub.entry.unique_id or hub.entry.entry_id)},
        name=hub.entry.title,
        manufacturer=MANUFACTURER,
        model=model,
        sw_version=info.version,
        hw_version=f"pysignalduino {LIB_VERSION}",
    )


def device_device_info(entry: ConfigEntry) -> DeviceInfo:
    data = entry.data
    return DeviceInfo(
        identifiers={(DOMAIN, data[CONF_DEVICE_ID])},
        name=entry.title,
        manufacturer=data[CONF_MODULE],
        model=data[CONF_MODEL],
        model_id=f"Protocol {data[CONF_PROTOCOL]}" if data.get(CONF_PROTOCOL) else None,
        serial_number=data[CONF_DEVICE_ID],
    )


class RadioEntity(Entity):
    """Entity of a radio; updates when the radio reports something."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: RadioHub, key: str) -> None:
        self.hub = hub
        self._attr_unique_id = f"{hub.entry.unique_id or hub.entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = radio_device_info(hub)

    @property
    def available(self) -> bool:
        return self.hub.available

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, self.hub.signal, self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
