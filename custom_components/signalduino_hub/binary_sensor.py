"""Binary sensors: connection of a radio, binary values of devices (battery, smoke, ...)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from pysignalduino.devices import DeviceMessage

from . import SignalduinoConfigEntry, get_bus, is_device_entry
from .const import CONF_DEVICE_ID, CONF_MODEL, CONF_MODULE, CONF_VALUES, SIGNAL_DEVICE_MESSAGE
from .entity import RadioEntity, device_device_info
from .hub import RadioHub
from .values import is_on, value_kind


async def async_setup_entry(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    if is_device_entry(entry):
        _setup_device(hass, entry, async_add_entities)
        return
    hub = entry.runtime_data
    assert hub is not None
    async_add_entities([ConnectionSensor(hub)])


class ConnectionSensor(RadioEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: RadioHub) -> None:
        super().__init__(hub, "connection")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.hub.available

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"state": str(self.hub.sd.state), "transport": str(self.hub.sd.transport)}


def _setup_device(
    hass: HomeAssistant, entry: SignalduinoConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    created: dict[str, DeviceBinarySensor] = {}

    def add(names: dict[str, str | None]) -> None:
        new = [
            DeviceBinarySensor(entry, name)
            for name, unit in names.items()
            if name not in created and value_kind(name, unit, entry.data[CONF_MODULE], entry.data[CONF_MODEL]).binary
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

    device_id = entry.data[CONF_DEVICE_ID]
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_DEVICE_MESSAGE.format(device_id), on_message))
    if (last := get_bus(hass).snapshot(device_id)) is not None:
        on_message(last)


class DeviceBinarySensor(BinarySensorEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SignalduinoConfigEntry, name: str) -> None:
        self.value_name = name
        self._kind = value_kind(name, None, entry.data[CONF_MODULE], entry.data[CONF_MODEL])
        self._attr_unique_id = f"{entry.data[CONF_DEVICE_ID]}_{name}"
        self._attr_device_info = device_device_info(entry)
        self._attr_device_class = self._kind.device_class  # type: ignore[assignment]
        if self._kind.named or self._kind.device_class is None:
            self._attr_name = name
        if self._kind.device_class == BinarySensorDeviceClass.BATTERY:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (
            self._attr_is_on is None
            and (last := await self.async_get_last_state()) is not None
            and last.state
            in (
                "on",
                "off",
            )
        ):
            self._attr_is_on = last.state == "on"

    @callback
    def update_value(self, value: Any) -> None:
        self._attr_is_on = is_on(self._kind, value)
        if self.hass is not None:  # a new entity gets its first value before it is added
            self.async_write_ha_state()
