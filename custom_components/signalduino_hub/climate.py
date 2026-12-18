"""Climate: FHT80b room thermostats (FHEM module FHT).

The thermostat reports its measured and desired temperature by radio; a
change sent from Home Assistant shows when the FHT80b confirms it (FHEM sets
no reading on ``set`` either). ``desired-temp off`` (5.5 °C) is HVAC off,
``on`` (30.5 °C) the maximum. Presets are FHEM's ``mode`` auto and manual.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import ATTR_HVAC_MODE, ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pysignalduino.devices import DeviceMessage

from . import SignalduinoConfigEntry, is_device_entry
from .const import CONF_MODULE
from .control import DeviceControlEntity
from .values import native_value, value_kind

CLIMATE_MODULES = frozenset({"FHT"})
MIN_TEMP = 5.5
MAX_TEMP = 30.5
DEFAULT_HEAT_TEMP = 20.0
PRESETS = ["auto", "manual"]


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if is_device_entry(entry) and entry.data[CONF_MODULE] in CLIMATE_MODULES:
        async_add_entities([FhtClimate(entry)])


def _temp(value: Any) -> float | None:
    if value == "on":
        return MAX_TEMP
    if value == "off":
        return MIN_TEMP
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class FhtClimate(DeviceControlEntity, ClimateEntity):
    _attr_name = None  # the device itself
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = PRESETS
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_target_temperature_step = 0.5
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )

    def __init__(self, entry: SignalduinoConfigEntry) -> None:
        super().__init__(entry, "climate")

    @property
    def current_temperature(self) -> float | None:
        return _temp(self.reading("measured-temp"))

    @property
    def target_temperature(self) -> float | None:
        return _temp(self.reading("desired-temp"))

    @property
    def hvac_mode(self) -> HVACMode | None:
        desired = self.reading("desired-temp")
        if desired is None:
            return None
        return HVACMode.OFF if desired == "off" else HVACMode.HEAT

    @property
    def hvac_action(self) -> HVACAction | None:
        valve = native_value(value_kind("actuator", None, "FHT"), self.reading("actuator"))
        if valve is None:
            return None
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        return HVACAction.HEATING if valve > 0 else HVACAction.IDLE

    @property
    def preset_mode(self) -> str | None:
        mode = self.reading("mode")
        return mode if mode in PRESETS else None

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if kwargs.get(ATTR_HVAC_MODE) == HVACMode.OFF:
            await self.async_set_hvac_mode(HVACMode.OFF)
            return
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.async_send("desired-temp", f"{round(float(temperature) * 2) / 2:.1f}")

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.async_send("desired-temp", "off")
        else:
            heat = _temp(self.reading("day-temp")) or DEFAULT_HEAT_TEMP
            await self.async_send("desired-temp", f"{heat:.1f}")

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self.async_send("mode", preset_mode)

    @callback
    def _on_message(self, message: DeviceMessage) -> None:
        self.async_write_ha_state()
