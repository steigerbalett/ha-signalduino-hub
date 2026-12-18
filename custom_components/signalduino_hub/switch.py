"""Switches: devices with the set commands on and off (IT, FS20, SD_UT sockets, ...)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import SignalduinoConfigEntry, is_device_entry
from .control import DeviceControlEntity, async_setup_controls, device_controls, state_is_on


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if not is_device_entry(entry):
        return
    async_setup_controls(
        hass,
        entry,
        lambda commands: [DeviceSwitch(entry)] if device_controls(hass, entry, commands).switch else [],
        async_add_entities,
    )


class DeviceSwitch(DeviceControlEntity, SwitchEntity, RestoreEntity):
    _attr_name = None  # the device itself

    def __init__(self, entry: SignalduinoConfigEntry) -> None:
        super().__init__(entry, "switch")
        self._restored: bool | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in ("on", "off"):
            self._restored = last.state == "on"

    @property
    def is_on(self) -> bool | None:
        state = state_is_on(self.reading("state"))
        return self._restored if state is None else state

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.async_send("on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_send("off")
