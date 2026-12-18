"""How device values (FHEM reading names) become Home Assistant entities."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    DEGREE,
    LIGHT_LUX,
    PERCENTAGE,
    UV_INDEX,
    UnitOfPrecipitationDepth,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)


@dataclass(frozen=True)
class ValueKind:
    binary: bool = False
    device_class: str | None = None
    unit: str | None = None
    state_class: SensorStateClass | None = None
    on_values: tuple[Any, ...] = ()  # binary: values that mean "on"


# FHEM reading name -> entity. Readings that are not listed become a sensor
# with the unit the decoder gives (numbers: measurement).
KNOWN: dict[str, ValueKind] = {
    "temperature": ValueKind(
        device_class=SensorDeviceClass.TEMPERATURE,
        unit=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "humidity": ValueKind(
        device_class=SensorDeviceClass.HUMIDITY, unit=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT
    ),
    "pressure": ValueKind(
        device_class=SensorDeviceClass.ATMOSPHERIC_PRESSURE,
        unit=UnitOfPressure.HPA,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "rain": ValueKind(
        device_class=SensorDeviceClass.PRECIPITATION,
        unit=UnitOfPrecipitationDepth.MILLIMETERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "windSpeed": ValueKind(
        device_class=SensorDeviceClass.WIND_SPEED,
        unit=UnitOfSpeed.METERS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "windGust": ValueKind(
        device_class=SensorDeviceClass.WIND_SPEED,
        unit=UnitOfSpeed.METERS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "windDirectionDegree": ValueKind(
        device_class=SensorDeviceClass.WIND_DIRECTION, unit=DEGREE, state_class=SensorStateClass.MEASUREMENT_ANGLE
    ),
    "brightness": ValueKind(
        device_class=SensorDeviceClass.ILLUMINANCE, unit=LIGHT_LUX, state_class=SensorStateClass.MEASUREMENT
    ),
    "uv": ValueKind(unit=UV_INDEX, state_class=SensorStateClass.MEASUREMENT),
    "batteryPercent": ValueKind(
        device_class=SensorDeviceClass.BATTERY, unit=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT
    ),
    "batteryState": ValueKind(binary=True, device_class=BinarySensorDeviceClass.BATTERY, on_values=("low", "1")),
    "batteryChanged": ValueKind(binary=True, on_values=("1",)),
    "smoke": ValueKind(binary=True, device_class=BinarySensorDeviceClass.SMOKE, on_values=("on", "alarm", "1")),
    "motion": ValueKind(binary=True, device_class=BinarySensorDeviceClass.MOTION, on_values=("on", "motion", "1")),
    "contact": ValueKind(binary=True, device_class=BinarySensorDeviceClass.OPENING, on_values=("open", "1")),
}


def value_kind(name: str, unit: str | None) -> ValueKind:
    kind = KNOWN.get(name)
    if kind is not None:
        return kind
    return ValueKind(unit=unit)


def is_on(kind: ValueKind, value: Any) -> bool:
    return str(value).lower() in {str(v).lower() for v in kind.on_values}
