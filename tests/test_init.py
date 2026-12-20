"""Radios: setup, entities, messages, duplicate filter across radios, unload."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.bus import MessageBus
from custom_components.signalduino_hub.const import EVENT_MESSAGE

from .fake_firmware import FakeFirmware
from .helpers import DMSG_0_3, MS_0_3, setup_radio, wait_for


async def test_setup_entities(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    assert firmware.received[:3] == ["XQ", "V", "XE"]
    registry = er.async_get(hass)
    entities = {e.translation_key: e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}
    assert set(entities) == {
        "connection",
        "firmware",
        "rssi",
        "messages_per_minute",
        "messages",
        "cc1101_frequency",
        "unknown_message",
    }
    assert hass.states.get(entities["connection"]).state == "on"
    assert hass.states.get(entities["firmware"]).state.startswith("V 3.5.4 SIGNALduino cc1101")
    freq = hass.states.get(entities["cc1101_frequency"])
    assert float(freq.state) == 433.92
    assert freq.attributes["patable"] == "5_dBm"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert firmware.received[-1] == "XQ"


async def test_message_event_and_unknown(
    hass: HomeAssistant, firmware: FakeFirmware, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 0.3 (CUL_TCM97001) is ported: pretend it is not, to see the event entity
    monkeypatch.setattr(MessageBus, "has_device_module", lambda self, msg: False)
    entry = await setup_radio(hass, firmware, options={"whitelist": "0.3", "hide_undecoded": False})
    events = []
    hass.bus.async_listen(EVENT_MESSAGE, events.append)
    await firmware.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: len(events) == 1)
    await hass.async_block_till_done()
    assert events[0].data["dmsg"] == DMSG_0_3
    assert events[0].data["radio"] == "Radio 1"

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("event", "signalduino_hub", f"{entry.unique_id}_unknown_message")
    state = hass.states.get(entity_id)
    assert state.attributes["event_type"] == "dmsg"
    assert state.attributes["dmsg"] == DMSG_0_3

    await firmware.push("\x02MS;P0=100;P1=-200;P2=300;D=0101010101;CP=0;SP=1;\x03")
    await wait_for(lambda: hass.states.get(entity_id).attributes["event_type"] == "undecoded")
    rssi = registry.async_get_entity_id("sensor", "signalduino_hub", f"{entry.unique_id}_rssi")
    assert float(hass.states.get(rssi).state) == -36.5


async def test_duplicate_over_two_radios(hass: HomeAssistant, firmware: FakeFirmware, firmware2: FakeFirmware) -> None:
    entry1 = await setup_radio(hass, firmware, title="Radio 1", options={"whitelist": "0.3"})
    entry2 = await setup_radio(hass, firmware2, title="Radio 2", options={"whitelist": "0.3"})
    events = []
    hass.bus.async_listen(EVENT_MESSAGE, events.append)
    await firmware.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: entry1.runtime_data.received == 1)
    await firmware2.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: entry2.runtime_data.received == 1)
    await hass.async_block_till_done()
    assert len(events) == 1
    assert entry2.runtime_data.duplicates == 1


async def test_reconnect_shows_unavailable(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    registry = er.async_get(hass)
    connection = registry.async_get_entity_id("binary_sensor", "signalduino_hub", f"{entry.unique_id}_connection")
    firmware.disconnect()
    await wait_for(lambda: hass.states.get(connection).state == "off")
    await wait_for(lambda: hass.states.get(connection).state == "on")
    assert firmware.connections == 2


async def test_undecoded_no_event_by_default(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware, options={"whitelist": "0.3"})
    entity_id = er.async_get(hass).async_get_entity_id("event", "signalduino_hub", f"{entry.unique_id}_unknown_message")
    await firmware.push("\x02MS;P0=100;P1=-200;P2=300;D=0101010101;CP=0;SP=1;\x03")
    await wait_for(lambda: entry.runtime_data.sd.parser.unknown_messages)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes.get("event_type") is None


async def test_timers_stop_with_the_last_entry(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    bus = get_bus(hass)
    assert bus._unsub_timer is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert bus._unsub_timer is None  # no module timers while nothing of the integration is loaded
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert bus._unsub_timer is not None
    await wait_for(lambda: entry.runtime_data.available)
