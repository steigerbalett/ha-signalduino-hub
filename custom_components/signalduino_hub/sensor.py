"""Sensors: radio counters and the values of devices."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory, UnitOfFrequency
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from pysignalduino.devices import DeviceMessage

from . import SignalduinoConfigEntry, get_bus, is_device_entry
from .const import CONF_DEVICE_ID, CONF_MODEL, CONF_MODULE, CONF_VALUES, SIGNAL_DEVICE_MESSAGE
from .entity import RadioEntity, device_device_info
from .hub import RadioHub
from .values import is_hidden, native_value, value_kind

RATE_UPDATE = timedelta(seconds=15)


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if is_device_entry(entry):
        _setup_device(hass, entry, async_add_entities)
        return
    hub = entry.runtime_data
    assert hub is not None
    async_add_entities(
        [
            VersionSensor(hub),
            RssiSensor(hub),
            RateSensor(hub),
            MessageCountSensor(hub),
            FrequencySensor(hub),
        ]
    )


class VersionSensor(RadioEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "firmware")

    @property
    def native_value(self) -> str | None:
        version = self.hub.sd.info.version
        return version[:255] if version else None


class RssiSensor(RadioEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "rssi")

    @property
    def native_value(self) -> float | None:
        return self.hub.sd.info.last_rssi


class RateSensor(RadioEntity, SensorEntity):
    _attr_native_unit_of_measurement = "msg/min"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "messages_per_minute")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # the rate also falls when nothing is received
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, RATE_UPDATE))

    @callback
    def _tick(self, _now: Any) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> int:
        return self.hub.messages_per_minute()


class MessageCountSensor(RadioEntity, SensorEntity):
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "messages")

    @property
    def native_value(self) -> int:
        return self.hub.received

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"also_received_by_other_radio": self.hub.duplicates}


class FrequencySensor(RadioEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.FREQUENCY
    _attr_native_unit_of_measurement = UnitOfFrequency.MEGAHERTZ
    _attr_suggested_display_precision = 3
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "cc1101_frequency")

    @property
    def available(self) -> bool:
        return super().available and self.hub.sd.info.cc1101_config is not None

    @property
    def native_value(self) -> float | None:
        config = self.hub.sd.info.cc1101_config
        return config.frequency if config else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self.hub.sd.info
        config = info.cc1101_config
        if config is None:
            return {}
        return {
            "bandwidth_khz": config.bandwidth,
            "rampl_db": config.rampl,
            "sensitivity_db": config.sens,
            "data_rate_kbaud": config.data_rate,
            "modulation": config.modulation,
            "deviation_khz": config.deviation,
            "patable": info.cc1101_power,
            "rfmode": info.rfmode_temp or info.rfmode,
            "message_types": info.config,
        }


# -- devices -----------------------------------------------------------------


def _setup_device(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    device_id = entry.data[CONF_DEVICE_ID]
    created: dict[str, DeviceValueSensor] = {}

    def add(names: dict[str, str | None]) -> None:
        new = [
            DeviceValueSensor(entry, name, unit)
            for name, unit in names.items()
            if name not in created
            and not is_hidden(name)
            and not value_kind(name, unit, entry.data[CONF_MODULE], entry.data[CONF_MODEL]).binary
        ]
        for entity in new:
            created[entity.value_name] = entity
        if new:
            async_add_entities(new)

    add(dict(entry.data.get(CONF_VALUES, {})))

    @callback
    def on_message(message: DeviceMessage) -> None:
        add({value.name: value.unit for value in message.values})
        for value in message.values:
            if value.name in created:
                created[value.name].update_value(value.value)
        _remember_values(hass, entry, message)

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_DEVICE_MESSAGE.format(device_id), on_message))
    if (last := get_bus(hass).snapshot(device_id)) is not None:
        on_message(last)


def _remember_values(hass: HomeAssistant, entry: SignalduinoConfigEntry, message: DeviceMessage) -> None:
    """Keep the value names in the entry, so the entities exist again after a restart."""
    known = dict(entry.data.get(CONF_VALUES, {}))
    names = {value.name: value.unit for value in message.values}
    if all(name in known for name in names):
        return
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_VALUES: {**known, **names}})


class DeviceValueSensor(RestoreSensor):
    """One value (FHEM reading) of a device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SignalduinoConfigEntry, name: str, unit: str | None) -> None:
        kind = self._kind = value_kind(name, unit, entry.data[CONF_MODULE], entry.data[CONF_MODEL])
        self.value_name = name
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{name}"
        self._attr_device_info = device_device_info(entry)
        self._attr_device_class = kind.device_class  # type: ignore[assignment]
        self._attr_native_unit_of_measurement = kind.unit
        self._attr_state_class = kind.state_class
        self._attr_entity_registry_enabled_default = kind.enabled
        if kind.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if kind.named or kind.device_class is None:
            self._attr_name = name
        if name.lower() in {"state", "button"}:
            self._attr_translation_key = name.lower()
            self._attr_name = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._attr_native_value is None and (last := await self.async_get_last_sensor_data()) is not None:
            self._attr_native_value = last.native_value

    @callback
    def update_value(self, value: Any) -> None:
        self._attr_native_value = native_value(self._kind, value)
        if self.hass is not None:  # a new entity gets its first value before it is added
            self.async_write_ha_state()
