"""How device values (FHEM reading names) become Home Assistant entities."""

from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
    CONCENTRATION_PARTS_PER_MILLION,
    DEGREE,
    LIGHT_LUX,
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UV_INDEX,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfLength,
    UnitOfPower,
    UnitOfPrecipitationDepth,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfVolume,
    UnitOfVolumetricFlux,
)

MEASUREMENT = SensorStateClass.MEASUREMENT


@dataclass(frozen=True)
class ValueKind:
    binary: bool = False
    device_class: str | None = None
    unit: str | None = None
    state_class: SensorStateClass | None = None
    on_values: tuple[Any, ...] = ()  # binary: values that mean "on"
    named: bool = False  # True: the entity takes the FHEM name, not the name of its device class
    diagnostic: bool = False
    enabled: bool = True

    @property
    def numeric(self) -> bool:
        return not self.binary and (self.unit is not None or self.state_class is not None)


_TEMPERATURE = ValueKind(
    device_class=SensorDeviceClass.TEMPERATURE, unit=UnitOfTemperature.CELSIUS, state_class=MEASUREMENT
)
_HUMIDITY = ValueKind(device_class=SensorDeviceClass.HUMIDITY, unit=PERCENTAGE, state_class=MEASUREMENT)
_WIND = ValueKind(
    device_class=SensorDeviceClass.WIND_SPEED, unit=UnitOfSpeed.METERS_PER_SECOND, state_class=MEASUREMENT
)
_LUX = ValueKind(device_class=SensorDeviceClass.ILLUMINANCE, unit=LIGHT_LUX, state_class=MEASUREMENT)
_UV = ValueKind(unit=UV_INDEX, state_class=MEASUREMENT)
_BATTERY_LOW = ValueKind(binary=True, device_class=BinarySensorDeviceClass.BATTERY, on_values=("low", "1"))
_VOLTAGE = ValueKind(device_class=SensorDeviceClass.VOLTAGE, unit=UnitOfElectricPotential.VOLT, state_class=MEASUREMENT)
_RAIN = ValueKind(
    device_class=SensorDeviceClass.PRECIPITATION,
    unit=UnitOfPrecipitationDepth.MILLIMETERS,
    state_class=SensorStateClass.TOTAL_INCREASING,
)
_DIAGNOSTIC = ValueKind(diagnostic=True, enabled=False)

# FHEM reading name -> entity. Readings that are not listed become a sensor
# with the FHEM name and the unit the decoder gives.
KNOWN: dict[str, ValueKind] = {
    "temperature": _TEMPERATURE,
    "humidity": _HUMIDITY,
    "pressure": ValueKind(
        device_class=SensorDeviceClass.ATMOSPHERIC_PRESSURE, unit=UnitOfPressure.HPA, state_class=MEASUREMENT
    ),
    "rain": _RAIN,
    "rain_total": replace(_RAIN, named=True),
    "rain_rate": ValueKind(
        device_class=SensorDeviceClass.PRECIPITATION_INTENSITY,
        unit=UnitOfVolumetricFlux.MILLIMETERS_PER_HOUR,
        state_class=MEASUREMENT,
        named=True,
    ),
    "windSpeed": _WIND,
    "wind_speed": _WIND,
    "windGust": replace(_WIND, named=True),
    "wind_avspeed": replace(_WIND, named=True),
    "windDirectionDegree": ValueKind(
        device_class=SensorDeviceClass.WIND_DIRECTION, unit=DEGREE, state_class=SensorStateClass.MEASUREMENT_ANGLE
    ),
    "brightness": _LUX,
    "lux": _LUX,
    "Lux": _LUX,
    "uv": _UV,
    "UV": _UV,
    "uv_val": _UV,
    "pm_2_5": ValueKind(
        device_class=SensorDeviceClass.PM25, unit=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, state_class=MEASUREMENT
    ),
    "pm_10": ValueKind(
        device_class=SensorDeviceClass.PM10, unit=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, state_class=MEASUREMENT
    ),
    "batteryPercent": ValueKind(
        device_class=SensorDeviceClass.BATTERY, unit=PERCENTAGE, state_class=MEASUREMENT, diagnostic=True
    ),
    "batteryVoltage": replace(_VOLTAGE, named=True, diagnostic=True),
    "battery": _BATTERY_LOW,
    "batteryState": replace(_BATTERY_LOW, named=True),
    "batteryChanged": ValueKind(binary=True, on_values=("1",), named=True),
    "smoke": ValueKind(binary=True, device_class=BinarySensorDeviceClass.SMOKE, on_values=("on", "alarm", "1")),
    "motion": ValueKind(binary=True, device_class=BinarySensorDeviceClass.MOTION, on_values=("on", "motion", "1")),
    "contact": ValueKind(binary=True, device_class=BinarySensorDeviceClass.OPENING, on_values=("open", "1")),
    # Revolt, LaCrosse
    "voltage": _VOLTAGE,
    "current": ValueKind(
        device_class=SensorDeviceClass.CURRENT, unit=UnitOfElectricCurrent.AMPERE, state_class=MEASUREMENT
    ),
    "power": ValueKind(device_class=SensorDeviceClass.POWER, unit=UnitOfPower.WATT, state_class=MEASUREMENT),
    "energy": (
        KNOWN_ENERGY := ValueKind(
            device_class=SensorDeviceClass.ENERGY,
            unit=UnitOfEnergy.KILO_WATT_HOUR,
            state_class=SensorStateClass.TOTAL_INCREASING,
        )
    ),
    "frequency": ValueKind(
        device_class=SensorDeviceClass.FREQUENCY, unit=UnitOfFrequency.HERTZ, state_class=MEASUREMENT
    ),
    "pf": ValueKind(device_class=SensorDeviceClass.POWER_FACTOR, state_class=MEASUREMENT),
    # own protocols of pysignalduino (Ecowitt, Bresser, MAX!, smoke alarms, ...)
    "pm_1": ValueKind(
        device_class=SensorDeviceClass.PM1, unit=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, state_class=MEASUREMENT
    ),
    "pm_4": ValueKind(unit=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER, state_class=MEASUREMENT, named=True),
    "co2": ValueKind(device_class=SensorDeviceClass.CO2, unit=CONCENTRATION_PARTS_PER_MILLION, state_class=MEASUREMENT),
    "moisture": ValueKind(device_class=SensorDeviceClass.MOISTURE, unit=PERCENTAGE, state_class=MEASUREMENT),
    "water": ValueKind(binary=True, device_class=BinarySensorDeviceClass.MOISTURE, on_values=("on", "1")),
    "tamper": ValueKind(binary=True, device_class=BinarySensorDeviceClass.TAMPER, on_values=("on", "1")),
    "fault": ValueKind(binary=True, device_class=BinarySensorDeviceClass.PROBLEM, on_values=("on",), named=True),
    "radioFault": ValueKind(binary=True, device_class=BinarySensorDeviceClass.PROBLEM, on_values=("on",), named=True),
    "muted": ValueKind(binary=True, on_values=("on",), named=True),
    "externalPower": ValueKind(binary=True, device_class=BinarySensorDeviceClass.PLUG, on_values=(1, "1"), named=True),
    "supercapVoltage": replace(_VOLTAGE, named=True, diagnostic=True),
    "tirePressure": ValueKind(
        device_class=SensorDeviceClass.PRESSURE, unit=UnitOfPressure.KPA, state_class=MEASUREMENT, named=True
    ),
    "depth": ValueKind(
        device_class=SensorDeviceClass.DISTANCE, unit=UnitOfLength.CENTIMETERS, state_class=MEASUREMENT, named=True
    ),
    "desiredTemperature": replace(_TEMPERATURE, named=True),
    "desired-temp": replace(_TEMPERATURE, named=True),
    "valveposition": ValueKind(unit=PERCENTAGE, state_class=MEASUREMENT, named=True),
    "lineTest": ValueKind(named=True),
    "pulses": ValueKind(state_class=SensorStateClass.TOTAL_INCREASING, named=True),
    "counter": ValueKind(state_class=SensorStateClass.TOTAL_INCREASING, named=True),
    "rain_start": _DIAGNOSTIC,
    "firmware": _DIAGNOSTIC,
    "sensor_id": _DIAGNOSTIC,
    "netId": _DIAGNOSTIC,
    "radioModule": _DIAGNOSTIC,
    "line": _DIAGNOSTIC,
    "eventNo": _DIAGNOSTIC,
    "level": _DIAGNOSTIC,
    "supervised": _DIAGNOSTIC,
    "gateway": _DIAGNOSTIC,
    "rferror": ValueKind(binary=True, device_class=BinarySensorDeviceClass.PROBLEM, on_values=(1, "1"), named=True),
    # the text of all values; the values have their own entities
    "state": ValueKind(enabled=False),
}
for _name in [
    "DEVTYPE",
    "DEVFAMILY",
    "RAW",
    "tsecs",
    "seqno",
    "total_cnt",
    "current_cnt",
    "peak_cnt",
    "basis",
    "checksum",
    "messageType",
    "sendmode",
    "channel",
    "id",
    "model",
    "type",
    "transmitter",
    "mode",
    "version",
    "error",
    "debug",
    "dcf",
    "dcfStatus",
    "cum_day",
    "cum_month",
    # switches and remotes (IT, SD_GT, SD_UT)
    "protocol",
    "unit",
    "group",
    "Version",
    "SystemCode",
    "bit0",
    "LastAction",
]:
    KNOWN[_name] = _DIAGNOSTIC

# readings with a number (LaCrosse channels 2..) or a probe name (Maverick)
_PATTERNS: tuple[tuple[re.Pattern[str], ValueKind], ...] = (
    (re.compile(r"temperature\d+|temp-food|temp-bbq|dewpoint\d*"), replace(_TEMPERATURE, named=True)),
    (re.compile(r"humidity\d+"), replace(_HUMIDITY, named=True)),
    (re.compile(r"windSpeed_.+|windGust_.+"), ValueKind(state_class=MEASUREMENT, named=True)),
    (  # CurrentCost channels
        re.compile(r"power\d"),
        ValueKind(device_class=SensorDeviceClass.POWER, unit=UnitOfPower.WATT, state_class=MEASUREMENT, named=True),
    ),
)

# CUL_EM: power and energy in the device units of its model
_CUL_EM: dict[str, dict[str, ValueKind]] = {
    "EMWZ": {
        "total": ValueKind(
            device_class=SensorDeviceClass.ENERGY,
            unit=UnitOfEnergy.KILO_WATT_HOUR,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        "current": ValueKind(device_class=SensorDeviceClass.POWER, unit=UnitOfPower.KILO_WATT, state_class=MEASUREMENT),
        "peak": ValueKind(
            device_class=SensorDeviceClass.POWER, unit=UnitOfPower.KILO_WATT, state_class=MEASUREMENT, named=True
        ),
    },
    "EMGZ": {
        "total": ValueKind(
            device_class=SensorDeviceClass.GAS,
            unit=UnitOfVolume.CUBIC_METERS,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        "current": ValueKind(state_class=MEASUREMENT, named=True),
        "peak": ValueKind(state_class=MEASUREMENT, named=True),
    },
}
_CUL_EM["EMEM"] = _CUL_EM["EMWZ"]

# readings whose meaning depends on the module
_BY_MODULE: dict[str, dict[str, ValueKind]] = {
    # WH55 water leak sensor
    "Ecowitt": {"alarm": ValueKind(binary=True, device_class=BinarySensorDeviceClass.MOISTURE, on_values=("on",))},
    "HM_SD": {
        "alarmTest": ValueKind(
            binary=True, device_class=BinarySensorDeviceClass.PROBLEM, on_values=("failed",), named=True
        ),
        "smokeChamber": ValueKind(
            binary=True, device_class=BinarySensorDeviceClass.PROBLEM, on_values=("degraded",), named=True
        ),
        "teamCall": _DIAGNOSTIC,
    },
    # smoke alarms: state Alarm / no Alarm
    "FLAMINGO": {
        "state": ValueKind(binary=True, device_class=BinarySensorDeviceClass.SMOKE, on_values=("Alarm",)),
        "alarmcounter": ValueKind(state_class=SensorStateClass.TOTAL_INCREASING, named=True),
        "lastReceive_ID": _DIAGNOSTIC,
    },
    "PCA301": {
        "consumption": ValueKind(
            device_class=SensorDeviceClass.ENERGY,
            unit=UnitOfEnergy.KILO_WATT_HOUR,
            state_class=SensorStateClass.TOTAL_INCREASING,
            named=True,
        ),
    },
    "RFXX10REC": {
        "Window": ValueKind(binary=True, device_class=BinarySensorDeviceClass.WINDOW, on_values=("Open",)),
        "statechange": _DIAGNOSTIC,
        "delay": _DIAGNOSTIC,
    },
    # the codes SD_GT learned for sending
    "SD_GT": dict.fromkeys(("LearnCodes", "CodesOn", "CodesOff", "SendCode", "SystemCodeDec"), _DIAGNOSTIC),
    # the state of these devices is the switch, light or event entity
    **{
        module: {"dim": _DIAGNOSTIC, "lastDimValue": _DIAGNOSTIC, "rollingCode": _DIAGNOSTIC}
        for module in ("IT", "FS20", "FS10", "SD_UT", "SD_RSL", "SD_BELL")
    },
    # shutters: the position is the cover entity, the rest is diagnostic
    **{
        module: dict.fromkeys(
            (
                "position",
                "exact",
                "parsestate",
                "received",
                "rolling_code",
                "enc_key",
                "motor",
                "pct",
                "cpos",
                "tpos",
                "button",
                "channel",
                "channel_control",
                "counter_receive",
                "counter_send",
                "last_digits",
                "repeat_message",
                "serial_receive",
                "user_info",
                "user_modus",
            ),
            _DIAGNOSTIC,
        )
        for module in ("SOMFY", "Dooya", "Siro", "SD_Rojaflex", "SD_Keeloq", "Fernotron", "KOPP_FC")
    },
    # FHT80b: the thermostat is the climate entity; valve opening, window and warnings as entities
    "FHT": {
        "temperature": _TEMPERATURE,
        "actuator": ValueKind(unit=PERCENTAGE, state_class=MEASUREMENT, named=True),
        "window": ValueKind(binary=True, device_class=BinarySensorDeviceClass.WINDOW, on_values=("open",)),
        "windowsensor": ValueKind(
            binary=True, device_class=BinarySensorDeviceClass.PROBLEM, on_values=("fault",), named=True
        ),
        "lowtemp": ValueKind(binary=True, device_class=BinarySensorDeviceClass.COLD, on_values=("warn",)),
        "batteryState": _BATTERY_LOW,
        "battery": _DIAGNOSTIC,  # the same as batteryState
        "warnings": ValueKind(named=True, diagnostic=True),
        **{
            f"actuator{n}": ValueKind(unit=PERCENTAGE, state_class=MEASUREMENT, named=True, enabled=False)
            for n in range(1, 9)
        },
    },
    "CUL_FHTTK": {
        "Window": ValueKind(binary=True, device_class=BinarySensorDeviceClass.WINDOW, on_values=("open",)),
        "batteryState": _BATTERY_LOW,
    },
    "IFB": {"batteryState": _BATTERY_LOW},
    "WMBUS": {
        "energy": KNOWN_ENERGY,
        "batteryState": _BATTERY_LOW,
        "RSSI": ValueKind(
            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
            unit=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
            state_class=MEASUREMENT,
            diagnostic=True,
            enabled=False,
        ),
    },
}
# readings of these modules not listed above: diagnostic, disabled (FHT has 60 settings, WMBUS a few per data block)
_MODULE_DEFAULT: dict[str, ValueKind] = {"FHT": _DIAGNOSTIC, "CUL_FHTTK": _DIAGNOSTIC, "IFB": _DIAGNOSTIC}
# WMBUS: the value of each data block is a sensor (number or text), its description diagnostic
_WMBUS_VALUE = re.compile(r"\d+_value|\d+_VIF_.+_value")
# WMBUS DeviceType (the 2nd part of the model MAN_type_version) -> what "volume" measures
_WMBUS_WATER_TYPES = frozenset({6, 7, 0x15, 0x16, 0x17})
_WMBUS_GAS_TYPES = frozenset({3})


_LEADING_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?=\s*%$)")


def is_hidden(name: str) -> bool:
    """FHEM's hidden readings (``.lastenergy``) get no entity."""
    return name.startswith(".")


def _wmbus_kind(name: str, model: str | None) -> ValueKind:
    if name == "volume":
        try:
            device_type = int(str(model).split("_")[1])
        except (IndexError, ValueError):
            device_type = -1
        if device_type in _WMBUS_WATER_TYPES:
            device_class = SensorDeviceClass.WATER
        elif device_type in _WMBUS_GAS_TYPES:
            device_class = SensorDeviceClass.GAS
        else:
            device_class = SensorDeviceClass.VOLUME
        return ValueKind(
            device_class=device_class, unit=UnitOfVolume.CUBIC_METERS, state_class=SensorStateClass.TOTAL_INCREASING
        )
    if _WMBUS_VALUE.fullmatch(name):
        return ValueKind(named=True)
    return _DIAGNOSTIC


def value_kind(name: str, unit: str | None, module: str | None = None, model: str | None = None) -> ValueKind:
    if module == "CUL_EM" and (kind := _CUL_EM.get(model or "", {}).get(name)) is not None:
        return kind
    if (kind := _BY_MODULE.get(module or "", {}).get(name)) is not None:
        return kind
    if module == "WMBUS" and name != "state":
        return _wmbus_kind(name, model)
    if module in _MODULE_DEFAULT and name not in KNOWN:
        return _MODULE_DEFAULT[module]
    kind = KNOWN.get(name)
    if kind is not None:
        return kind
    for pattern, pattern_kind in _PATTERNS:
        if pattern.fullmatch(name):
            return pattern_kind
    return ValueKind(unit=unit, named=True)


def native_value(kind: ValueKind, value: Any) -> Any:
    """FHEM keeps many numbers as text ("23.5"); a numeric sensor needs a number."""
    if not kind.numeric or isinstance(value, int | float):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        # "35%" (FHT actuator); a text without a leading number ("syncnow") has no value
        match = _LEADING_NUMBER.match(str(value))
        return float(match.group(0)) if match else None


def is_on(kind: ValueKind, value: Any) -> bool:
    return str(value).lower() in {str(v).lower() for v in kind.on_values}
