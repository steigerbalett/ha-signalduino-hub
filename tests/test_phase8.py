"""Phase 8: own protocols of pysignalduino (Ecowitt, Hekatron, ...), receive only."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pysignalduino import DecodedMessage

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.values import value_kind

from .fake_firmware import FakeFirmware
from .helpers import setup_radio
from .test_switching import _add, _entity, _entry

# Ecowitt WH45: 27.8 C, 60 %, CO2 560 ppm (CRC-8 and sum as the sensor sends them)
WH45 = "4500123402A63C00FA012C0230"


def _wh45() -> str:
    data = bytearray.fromhex(WH45)
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    data.append(crc)
    data.append(sum(data) & 0xFF)
    return data.hex().upper()


def test_value_kinds_of_the_new_readings() -> None:
    assert value_kind("co2", None).device_class == "carbon_dioxide"
    assert value_kind("moisture", None).device_class == "moisture"
    assert value_kind("water", None).binary
    assert value_kind("alarm", None, "Ecowitt").device_class == "moisture"
    assert value_kind("tirePressure", None).unit == "kPa"
    assert value_kind("depth", None).unit == "cm"
    assert value_kind("power1", None).device_class == "power"
    assert value_kind("smokeChamber", None, "HM_SD").binary


async def test_ecowitt_wh45_sensors(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry("Ecowitt_WH45_001234", "Ecowitt", "WH45", "Ecowitt_WH45_001234"))
    get_bus(hass).async_publish("Radio 1", DecodedMessage("1000", f"X1000#{_wh45()}", "", "MN"))
    await hass.async_block_till_done()
    co2 = hass.states.get(_entity(hass, "sensor", "Ecowitt_WH45_001234_co2"))
    assert co2.state == "560"
    assert co2.attributes["unit_of_measurement"] == "ppm"
    assert hass.states.get(_entity(hass, "sensor", "Ecowitt_WH45_001234_temperature")).state == "27.8"


async def test_smoke_alarm_has_no_send_entities(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry("Hekatron_987654", "Hekatron", "Genius_Plus_X", "Hekatron_987654")
    await _add(hass, entry)
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert not [e for e in entries if e.domain in ("button", "switch", "light", "cover")]
