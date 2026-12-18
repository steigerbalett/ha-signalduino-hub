"""Event entities: of a radio, messages no device module knows yet; of a remote, its button presses."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysignalduino.devices import DeviceMessage

from . import SignalduinoConfigEntry, get_bus, is_device_entry
from .const import CONF_DEVICE_ID, CONF_MODULE, SIGNAL_DEVICE_MESSAGE
from .control import EVENT_MODULES, EVENT_OTHER, first_word
from .entity import RadioEntity, device_device_info
from .hub import RadioHub

EVENT_DMSG = "dmsg"  # a protocol decoded it, no device module for it yet
EVENT_UNDECODED = "undecoded"  # no protocol decoded it


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if is_device_entry(entry):
        if entry.data[CONF_MODULE] in EVENT_MODULES:
            commands = get_bus(hass).commands(entry.data[CONF_DEVICE_ID])
            async_add_entities([DeviceButtonEvent(entry, commands)])
        return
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


class DeviceButtonEvent(EventEntity):
    """A message of the device itself: a button of the remote, the doorbell, a switch used by hand.

    The event type is the FHEM state (``on``, ``ring``, ``btn_1`` ...); a state
    outside the known ones is ``other`` with the state as attribute.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "button_press"

    def __init__(self, entry: SignalduinoConfigEntry, commands: list[str]) -> None:
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{self.device_id}_button_press"
        self._attr_device_info = device_device_info(entry)
        known = set(commands) | EVENT_MODULES[entry.data[CONF_MODULE]]
        self._attr_event_types = [*sorted(t for t in known if t != EVENT_OTHER), EVENT_OTHER]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_DEVICE_MESSAGE.format(self.device_id), self._on_message)
        )

    @callback
    def _on_message(self, message: DeviceMessage) -> None:
        if not message.dmsg:  # Home Assistant switched it (set command), not the device
            return
        state = next((value.value for value in message.values if value.name == "state"), None)
        if state is None:
            return
        word = first_word(state)
        event_type = word if word in self._attr_event_types else EVENT_OTHER
        self._trigger_event(event_type, {"state": str(state)})
        self.async_write_ha_state()
