"""Phase 5: shutters as covers (position from the drive times, the stop sent on time, saved counters)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pysignalduino import DecodedMessage

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.const import DOMAIN
from custom_components.signalduino_hub.diagnostics import async_get_config_entry_diagnostics

from .fake_firmware import FakeFirmware
from .helpers import setup_radio, wait_for
from .test_switching import _add, _entity, _entry, _sent

DOOYA = "Dooya_0100100000000101101101111011_1"
FAST = {
    "drive-down-time-to-100": "0.8",
    "drive-down-time-to-close": "1",
    "drive-up-time-to-open": "1",
    "drive-up-time-to-100": "0.2",
}


async def test_dooya_cover_open_close_stop(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry(DOOYA, "Dooya", "Dooya", "0100100000000101101101111011_1"))
    cover = _entity(hass, "cover", f"{DOOYA}_cover")
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("switch", DOMAIN, f"{DOOYA}_switch") is None  # on/off are the cover
    assert registry.async_get_entity_id("button", DOMAIN, f"{DOOYA}_set_on") is None
    assert registry.async_get_entity_id("button", DOMAIN, f"{DOOYA}_set_prog") is not None
    state = hass.states.get(cover)
    assert state.attributes["supported_features"] & 4 == 0  # no SET_POSITION without drive times

    await hass.services.async_call("cover", "close_cover", {"entity_id": cover}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 1)
    assert hass.states.get(cover).state == "closed"
    await hass.services.async_call("cover", "open_cover", {"entity_id": cover}, blocking=True)
    assert hass.states.get(cover).state == "open"
    await hass.services.async_call("cover", "stop_cover", {"entity_id": cover}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 3)


async def test_dooya_position_sends_stop_on_time(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry(DOOYA, "Dooya", "Dooya", "0100100000000101101101111011_1", {"attributes": FAST}))
    cover = _entity(hass, "cover", f"{DOOYA}_cover")
    assert hass.states.get(cover).attributes["supported_features"] & 4
    await hass.services.async_call("cover", "set_cover_position", {"entity_id": cover, "position": 50}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 1)
    assert hass.states.get(cover).state == "closing"
    # the stop comes from the module timer, well before the next 5 s round
    await wait_for(lambda: len(_sent(firmware)) == 2, timeout=2.5)
    await hass.async_block_till_done()
    assert hass.states.get(cover).attributes["current_position"] == 50
    assert hass.states.get(cover).state == "open"


async def test_somfy_cover_and_rolling_code_saved(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry("SOMFY_8AE785", "SOMFY", "somfyshutter", "8AE785 A0 0010")
    await _add(hass, entry)
    cover = _entity(hass, "cover", "SOMFY_8AE785_cover")
    await hass.services.async_call("cover", "close_cover", {"entity_id": cover}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 1)
    bus = get_bus(hass)
    saved = bus._data_to_save()
    assert saved["devices"]["SOMFY_8AE785"]["readings"]["rolling_code"][0] == "0011"
    # the rolling code and key of the remote Home Assistant emulates stay out of the diagnostics
    readings = (await async_get_config_entry_diagnostics(hass, entry))["device"]["readings"]
    assert readings["rolling_code"] == readings["enc_key"] == "**REDACTED**"


async def test_kopp_block_counter_survives_restart(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry("KOPP_FC_FA5E_21", "KOPP_FC", "KOPP_FC", "21 FA5E 02")
    await _add(hass, entry)
    bus = get_bus(hass)
    await bus.async_send("KOPP_FC_FA5E_21", "on")
    await bus.async_send("KOPP_FC_FA5E_21", "on")
    saved = bus._data_to_save()
    assert saved["devices"]["KOPP_FC_FA5E_21"]["internals"] == {"blkctr": 2}
    # the device is defined again (restart): the counter comes from the store
    bus.context.remove("KOPP_FC_FA5E_21")
    bus.async_add_device("KOPP_FC_FA5E_21", "KOPP_FC", {}, "21 FA5E 02")
    assert bus.context.get("KOPP_FC_FA5E_21").internals["blkctr"] == 2


async def test_options_refuse_bad_drive_time(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry(DOOYA, "Dooya", "Dooya", "0100100000000101101101111011_1")
    await _add(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"attributes": "drive-down-time-to-100 abc"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"attributes": "invalid_definition"}
    assert result["description_placeholders"]["error"]


async def test_remote_button_event(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    found = get_bus(hass)
    await _add(hass, _entry(DOOYA, "Dooya", "Dooya", "0100100000000101101101111011_1"))
    event = _entity(hass, "event", f"{DOOYA}_button_press")
    found.async_publish("Radio 1", DecodedMessage("16", "P16#4805B7B111", "", "MS"))
    await hass.async_block_till_done()
    assert hass.states.get(event).attributes["event_type"] in ("off", "other")
