"""Phase 6: FHT80b climate, FHT80TF window contacts, Funkbus remotes, Wireless M-Bus meters."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pysignalduino import DecodedMessage

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.const import DOMAIN
from custom_components.signalduino_hub.diagnostics import async_get_config_entry_diagnostics

from .fake_firmware import FakeFirmware
from .helpers import setup_radio, wait_for
from .test_switching import _add, _entity, _entry, _sent

WMBUS_PLAIN = "b1D444304785634120107CAA17A2A0000000C1378563412426C7F1C024D51FD170000AF01"
WMBUS_MODE5 = (
    "b2E4443042143658701075A457A330020059203380A67BB0EAE7D30432811D379A5B302C218F6F6FD7C8BDBA21061BD0608BCF4C1D5705F"
)
AES_KEY = "000102030405060708090A0B0C0D0E0F"


def _publish(hass: HomeAssistant, pid: str, dmsg: str) -> None:
    get_bus(hass).async_publish("Radio 1", DecodedMessage(pid, dmsg, "", "MN"))


async def test_fht_climate(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry("FHT_1740", "FHT", "fht80b", "1740"))
    climate = _entity(hass, "climate", "FHT_1740_climate")
    registry = er.async_get(hass)
    assert not [
        e
        for e in er.async_entries_for_config_entry(registry, hass.config_entries.async_entries(DOMAIN)[1].entry_id)
        if e.domain == "button"
    ]
    for dmsg in (
        "810c04xx0909a001174042006909",
        "810c04xx0909a00117404300690100",
        "810c04xx0909a00117404100692a",
        "810c04xx0909a00117403e006900",
        "810c04xx0909a00117400000A659",
    ):
        _publish(hass, "73", dmsg)
    await hass.async_block_till_done()
    state = hass.states.get(climate)
    assert state.attributes["current_temperature"] == 26.5
    assert state.attributes["temperature"] == 21.0
    assert state.attributes["preset_mode"] == "auto"
    assert state.attributes["hvac_action"] == "heating"
    assert state.state == "heat"
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": climate, "temperature": 22.5}, blocking=True
    )
    await wait_for(lambda: len(_sent(firmware)) == 1)
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "off"}, blocking=True
    )
    await wait_for(lambda: len(_sent(firmware)) == 2)
    valve = _entity(hass, "sensor", "FHT_1740_actuator")
    assert hass.states.get(valve).state == "35.0"


async def test_fhttk_window(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry("CUL_FHTTK_66e5dc", "CUL_FHTTK", "CUL_FHTTK", "66e5dc"))
    _publish(hass, "70", "T66E5DC01")
    await hass.async_block_till_done()
    window = _entity(hass, "binary_sensor", "CUL_FHTTK_66e5dc_Window")
    assert hass.states.get(window).state == "on"
    assert hass.states.get(window).attributes["device_class"] == "window"


async def test_ifb_remote_event(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry("IFB43_FAE8_A_1", "IFB", "Funkbus", "IFB43_FAE8_A_1"))
    event = _entity(hass, "event", "IFB43_FAE8_A_1_button_press")
    _publish(hass, "119", "J2C175F30008F")
    await hass.async_block_till_done()
    assert hass.states.get(event).attributes["event_type"] == "off"


async def test_wmbus_meter_with_key(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry(
        "WMBUS_ABC_87654321_1_7", "WMBUS", "ABC_7_1", "ABC 87654321 1 7", {"attributes": {"AESkey": AES_KEY}}
    )
    await _add(hass, entry)
    _publish(hass, "133", WMBUS_MODE5)
    await hass.async_block_till_done()
    volume = _entity(hass, "sensor", "WMBUS_ABC_87654321_1_7_volume")
    state = hass.states.get(volume)
    assert state.state == "12345.678"
    assert state.attributes["device_class"] == "water"
    assert state.attributes["unit_of_measurement"] == "m³"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["options"]["attributes"]["AESkey"] == "**REDACTED**"
    assert diagnostics["device"]["attributes"]["AESkey"] == "**REDACTED**"
    assert not er.async_get(hass).async_get_entity_id("button", DOMAIN, "WMBUS_ABC_87654321_1_7_set_rawmsg")


async def test_wmbus_offered_when_received(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    _publish(hass, "134", WMBUS_PLAIN)
    _publish(hass, "134", WMBUS_PLAIN)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(f["context"].get("unique_id") == "WMBUS_ABC_12345678_1_7" for f in flows)
