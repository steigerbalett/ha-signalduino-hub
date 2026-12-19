"""Protection against receiver noise: flood of new devices, weak checksums, slow messages."""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from pysignalduino import DecodedMessage
from pysignalduino.devices import DeviceMessage, Value
import pytest

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.const import DOMAIN, OFFER_LIMIT

from .fake_firmware import FakeFirmware
from .helpers import setup_radio
from .test_settings import Clock


def _device(device_id: str, module: str = "SD_WS") -> DeviceMessage:
    return DeviceMessage(device_id, module, "model", "1000", (Value("state", "on"),))


def _offers(hass: HomeAssistant) -> list[str]:
    return [flow["context"]["unique_id"] for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)]


async def test_flood_of_new_devices_is_not_offered(
    hass: HomeAssistant, firmware: FakeFirmware, caplog: pytest.LogCaptureFixture
) -> None:
    await setup_radio(hass, firmware)
    bus = get_bus(hass)
    clock = Clock()
    bus._clock = clock
    with caplog.at_level(logging.WARNING):
        for number in range(OFFER_LIMIT + 3):
            bus._device_message(_device(f"noise_{number}"), False)
        await hass.async_block_till_done()
    assert len(_offers(hass)) == OFFER_LIMIT
    assert caplog.text.count("probably noise") == 1  # logged once a minute, not per device
    clock.now += 61  # a minute later: a device that is still sending gets offered
    bus._device_message(_device(f"noise_{OFFER_LIMIT}"), False)
    await hass.async_block_till_done()
    assert f"noise_{OFFER_LIMIT}" in _offers(hass)


async def test_device_without_checksum_needs_two_messages(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    bus = get_bus(hass)
    clock = Clock()
    bus._clock = clock
    bus._device_message(_device("GS558_1", "SD_OOK_Extra"), False)
    await hass.async_block_till_done()
    assert not _offers(hass)
    clock.now += 30
    bus._device_message(_device("GS558_1", "SD_OOK_Extra"), False)
    await hass.async_block_till_done()
    assert _offers(hass) == ["GS558_1"]


async def test_slow_message_is_logged(
    hass: HomeAssistant, firmware: FakeFirmware, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    await setup_radio(hass, firmware)
    bus = get_bus(hass)
    ticks = iter((0.0, 0.2))
    monkeypatch.setattr("custom_components.signalduino_hub.bus.time.perf_counter", lambda: next(ticks, 0.2))
    with caplog.at_level(logging.WARNING):
        bus.async_publish("Radio 1", DecodedMessage("7", "P7#B1811AA2C", "", "MS"))
    assert "took 200 ms in the event loop" in caplog.text
