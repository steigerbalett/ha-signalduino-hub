"""Lights: devices with on, off and dim (IT dimmers, FS20 dimmers)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import SignalduinoConfigEntry, is_device_entry
from .control import (
    DeviceControlEntity,
    async_setup_controls,
    device_commands,
    device_controls,
    dim_levels,
    dim_percent,
    state_is_on,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if not is_device_entry(entry):
        return
    async_setup_controls(
        hass,
        entry,
        lambda commands: [DeviceLight(entry)] if device_controls(hass, entry, commands).light else [],
        async_add_entities,
    )


class DeviceLight(DeviceControlEntity, LightEntity, RestoreEntity):
    _attr_name = None  # the device itself
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, entry: SignalduinoConfigEntry) -> None:
        super().__init__(entry, "light")
        self._restored: bool | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in ("on", "off"):
            self._restored = last.state == "on"

    @property
    def is_on(self) -> bool | None:
        state = state_is_on(self.reading("state"))
        return self._restored if state is None else state

    @property
    def brightness(self) -> int | None:
        percent = dim_percent(self.reading("state"), self.reading("dim"))
        if percent is None:
            return 255 if self.is_on else None
        return round(max(0, min(percent, 100)) * 255 / 100)

    async def async_turn_on(self, **kwargs: Any) -> None:
        levels = dim_levels(device_commands(self.hass, self.entry))
        if ATTR_BRIGHTNESS in kwargs and levels:
            # the dim levels of the device: FS20 and IT V3 in steps of 6.25 %, HE800 of 12.5 %
            wanted = kwargs[ATTR_BRIGHTNESS] * 100 / 255
            await self.async_send("dim", str(min(levels, key=lambda level: abs(level - wanted))))
        else:
            await self.async_send("on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_send("off")
