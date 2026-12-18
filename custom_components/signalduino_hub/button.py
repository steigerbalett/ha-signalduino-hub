"""Buttons: the set commands of a device that are not on/off/dim (remote buttons, doorbell ring, ...)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysignalduino import devices

from . import SignalduinoConfigEntry, is_device_entry
from .const import CONF_MODULE
from .control import DeviceControlEntity, async_setup_controls, device_controls


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if not is_device_entry(entry):
        return

    def make(commands: list[str]) -> list[DeviceButton]:
        found = device_controls(hass, entry, commands)
        return [DeviceButton(entry, command, enabled=not found.main) for command in found.buttons]

    async_setup_controls(hass, entry, make, async_add_entities)


class DeviceButton(DeviceControlEntity, ButtonEntity):
    def __init__(self, entry: SignalduinoConfigEntry, command: str, *, enabled: bool) -> None:
        super().__init__(entry, f"set_{command}")
        self.command = command
        self._attr_name = command
        self._attr_entity_registry_enabled_default = enabled
        if not devices.can_send(entry.data[CONF_MODULE]):  # FLAMINGO Counterreset: only a reading
            self._attr_entity_category = EntityCategory.CONFIG
            self._attr_assumed_state = False

    async def async_press(self) -> None:
        await self.async_send(self.command)
