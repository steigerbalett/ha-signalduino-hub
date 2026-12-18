"""longids and minsecs for all radios, LaCrosse battery change."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from pysignalduino import DecodedMessage

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.const import DOMAIN, SIGNAL_DEVICE_MESSAGE

from .fake_firmware import FakeFirmware
from .helpers import setup_radio
from .test_switching import _add, _entity, _entry

SD_WS07 = DecodedMessage("7", "P7#B1811AA2C", "", "MS")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _count(hass: HomeAssistant, device_id: str) -> list[object]:
    calls: list[object] = []
    async_dispatcher_connect(hass, SIGNAL_DEVICE_MESSAGE.format(device_id), calls.append)
    return calls


async def test_options_for_all_radios(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    first = await setup_radio(hass, firmware)
    result = await hass.config_entries.options.async_init(first.entry_id)
    assert result["data_schema"]({})["minsecs"] == 10
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "whitelist": "",
            "blacklist": "",
            "max_mu_msg_repeat": 4,
            "double_msg_check_ids": "",
            "cc1101_frequency": 433.92,
            "auto_add_devices": False,
            "hide_undecoded": True,
            "longids": " 1 ",
            "minsecs": 30,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    bus = get_bus(hass)
    assert (bus.longids, bus.minsecs) == ("1", 30)
    assert bus.context.io_attributes["longids"] == "1"
    assert first.options["longids"] == "1"


async def test_minsecs_drops_the_same_values(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry("SD_WS07_TH_1", "SD_WS07", "SD_WS07_TH", "SD_WS07_TH_1"))
    bus = get_bus(hass)
    clock = Clock()
    bus._clock = clock
    calls = _count(hass, "SD_WS07_TH_1")
    for step in (0, 5, 11):  # the same dmsg after more than 2 s: not the cross-radio filter
        clock.now = 1000.0 + step
        bus.async_publish("Radio 1", SD_WS07)
    await hass.async_block_till_done()
    assert len(calls) == 2  # 5 s later dropped (minsecs 10), 11 s later passed
    bus.context.devices["SD_WS07_TH_1"].attributes["minsecs"] = "0"  # device option
    clock.now += 3
    bus.async_publish("Radio 1", SD_WS07)
    await hass.async_block_till_done()
    assert len(calls) == 3


async def test_longids_change_keeps_older_devices(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    await _add(hass, _entry("SD_WS07_TH_1", "SD_WS07", "SD_WS07_TH", "SD_WS07_TH_1"))  # created without longids
    bus = get_bus(hass)
    bus.apply_settings("1", 0)
    calls = _count(hass, "SD_WS07_TH_1")
    bus.async_publish("Radio 1", SD_WS07)
    await hass.async_block_till_done()
    assert len(calls) == 1  # still the old device
    assert "SD_WS07_TH_B11" not in bus.context.devices


async def test_lacrosse_battery_replaced(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry("2A", "LaCrosse", "TX29DTH-IT", "2A")
    await _add(hass, entry)
    bus = get_bus(hass)
    bus.apply_settings(None, 0)
    bus.async_publish("Radio 1", DecodedMessage("100", "OK 9 42 1 4 212 44", "", "MN"))
    button = _entity(hass, "button", "2A_replace_battery")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    calls = _count(hass, "2A")
    bus.async_publish("Radio 1", DecodedMessage("100", "OK 9 44 129 4 212 44", "", "MN"))  # new id, new battery
    bus.async_publish("Radio 1", DecodedMessage("100", "OK 9 44 1 4 220 45", "", "MN"))
    await hass.async_block_till_done()
    assert entry.data["address"] == "2C"
    assert calls and calls[-1].device_id == "2A"
    assert not [f for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN) if "2C" in str(f["context"])]
