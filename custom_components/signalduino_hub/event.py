"""Event entity of a radio: messages no device module knows yet."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SignalduinoConfigEntry
from .entity import RadioEntity
from .hub import RadioHub

EVENT_DMSG = "dmsg"  # a protocol decoded it, no device module for it yet
EVENT_UNDECODED = "undecoded"  # no protocol decoded it


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    if hub is None:
        return
    async_add_entities([UnknownMessageEvent(hub)])


class UnknownMessageEvent(RadioEntity, EventEntity):
    _attr_event_types = [EVENT_DMSG, EVENT_UNDECODED]
    # raw messages can come often; keep them out of the recorder
    _unrecorded_attributes = frozenset({"rmsg", "dmsg", "rssi", "protocol", "module"})

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "unknown_message")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.hub.unknown_listeners.append(self._on_unknown)
        self.async_on_remove(lambda: self.hub.unknown_listeners.remove(self._on_unknown))

    @callback
    def _on_unknown(self, event_type: str, data: dict[str, Any]) -> None:
        self._trigger_event(event_type, data)
        self.async_write_ha_state()
