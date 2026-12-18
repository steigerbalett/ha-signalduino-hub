"""Covers: shutters and awnings (SOMFY, Dooya, Siro, SD_Rojaflex, SD_Keeloq, Fernotron).

The radio gets no answer from the motor. The position comes from the module
like in FHEM: from the drive times (``drive-down-time-to-close`` ...) while the
shutter moves, or from what the shutter itself reports (SD_Rojaflex). Without
drive times only open, closed and stop are known.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import ATTR_POSITION, CoverDeviceClass, CoverEntity, CoverEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from pysignalduino.devices import Cover, DeviceMessage

from . import SignalduinoConfigEntry, get_bus, is_device_entry
from .control import DeviceControlEntity, device_cover


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if not is_device_entry(entry):
        return
    cover = device_cover(hass, entry)
    if cover is not None:
        async_add_entities([DeviceCover(entry, cover)])


class DeviceCover(DeviceControlEntity, CoverEntity, RestoreEntity):
    _attr_name = None  # the device itself

    def __init__(self, entry: SignalduinoConfigEntry, cover: Cover) -> None:
        super().__init__(entry, "cover")
        self.cover = cover
        self._restored: int | None = None
        features = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE
        if cover.stop_cmd:
            features |= CoverEntityFeature.STOP
        self._attr_supported_features = features
        self._attr_device_class = CoverDeviceClass.SHUTTER

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            position = last.attributes.get("current_position")
            if isinstance(position, int):
                self._restored = position
        self._update_features()

    def _record(self) -> Any:
        return get_bus(self.hass).context.get(self.device_id)

    @callback
    def _update_features(self) -> None:
        """SET_POSITION only when the module can drive to a position (needs the drive times)."""
        record = self._record()
        features = self._attr_supported_features & ~CoverEntityFeature.SET_POSITION
        if record is not None and self.cover.position is not None and self.cover.position(record, 50) is not None:
            features |= CoverEntityFeature.SET_POSITION
        self._attr_supported_features = features
        # SOMFY attr positionInverse: an awning (100 = rolled out)
        inverse = record is not None and record.attr("positionInverse") not in (None, "0", "")
        self._attr_device_class = CoverDeviceClass.AWNING if inverse else CoverDeviceClass.SHUTTER

    @property
    def current_cover_position(self) -> int | None:
        record = self._record()
        closed = self.cover.closed_percent(record) if record is not None else None
        if closed is None:
            return self._restored
        return max(0, min(100, 100 - int(closed)))

    @property
    def is_closed(self) -> bool | None:
        position = self.current_cover_position
        return None if position is None else position == 0

    def _moving(self) -> str | None:
        record = self._record()
        return self.cover.moving(record) if record is not None and self.cover.moving is not None else None

    @property
    def is_opening(self) -> bool:
        return self._moving() == "opening"

    @property
    def is_closing(self) -> bool:
        return self._moving() == "closing"

    async def async_open_cover(self, **kwargs: Any) -> None:
        await self.async_send(self.cover.open_cmd)

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self.async_send(self.cover.close_cmd)

    async def async_stop_cover(self, **kwargs: Any) -> None:
        if self.cover.stop_cmd:
            await self.async_send(self.cover.stop_cmd)

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        record = self._record()
        if record is None or self.cover.position is None:
            return
        words = self.cover.position(record, 100 - int(kwargs[ATTR_POSITION]))
        if words:
            await self.async_send(words[0], *words[1:])

    @callback
    def _on_message(self, message: DeviceMessage) -> None:
        self._update_features()
        self.async_write_ha_state()
