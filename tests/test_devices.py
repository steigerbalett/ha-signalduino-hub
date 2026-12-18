"""Device management with a test decoder (the real client modules come in Phase 3)."""

from __future__ import annotations

from collections.abc import Iterator

from homeassistant.config_entries import SOURCE_IGNORE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pysignalduino import DecodedMessage, devices
from pysignalduino.devices import DeviceMessage, Value
import pytest

from custom_components.signalduino_hub.const import DOMAIN

from .fake_firmware import FakeFirmware
from .helpers import MS_0_3, setup_radio, wait_for


@pytest.fixture
def test_decoder() -> Iterator[list[DeviceMessage]]:
    """Protocol 0.3 (clientmodule CUL_TCM97001) as a fake weather sensor."""
    made: list[DeviceMessage] = []

    def decode(msg: DecodedMessage) -> list[DeviceMessage]:
        device = DeviceMessage(
            "CUL_TCM97001_1",
            "CUL_TCM97001",
            "Test sensor",
            msg.protocol_id,
            (Value("temperature", 21.5, "°C"), Value("humidity", 55, "%"), Value("batteryState", "ok")),
            msg.dmsg,
            msg.rssi,
        )
        made.append(device)
        return [device]

    devices.register("CUL_TCM97001", decode)
    yield made
    devices._DECODERS.pop("CUL_TCM97001", None)


async def test_new_device_is_offered(hass: HomeAssistant, firmware: FakeFirmware, test_decoder: list) -> None:
    await setup_radio(hass, firmware, options={"whitelist": "0.3"})
    await firmware.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: bool(hass.config_entries.flow.async_progress_by_handler(DOMAIN)))
    flow = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    assert flow["step_id"] == "device_confirm"
    assert flow["context"]["unique_id"] == "CUL_TCM97001_1"

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    device_entry = result["result"]

    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, device_entry.entry_id)
    by_key = {e.unique_id: e.entity_id for e in entities}
    assert set(by_key) == {"CUL_TCM97001_1_temperature", "CUL_TCM97001_1_humidity", "CUL_TCM97001_1_batteryState"}
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "CUL_TCM97001_1"), device_entry.entry_id)
    assert device is not None
    assert device.model == "Test sensor"

    # the values of the message that made the offer are shown at once
    await hass.async_block_till_done()
    assert hass.states.get(by_key["CUL_TCM97001_1_temperature"]).state == "21.5"
    assert hass.states.get(by_key["CUL_TCM97001_1_humidity"]).state == "55"
    assert hass.states.get(by_key["CUL_TCM97001_1_batteryState"]).state == "off"


async def test_auto_add(hass: HomeAssistant, firmware: FakeFirmware, test_decoder: list) -> None:
    await setup_radio(hass, firmware, options={"whitelist": "0.3", "auto_add_devices": True})
    await firmware.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: len(hass.config_entries.async_entries(DOMAIN)) == 2)
    await hass.async_block_till_done()
    device_entry = next(e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get("kind") == "device")
    assert device_entry.data["values"] == {"temperature": "°C", "humidity": "%", "batteryState": None}


async def test_ignored_device(hass: HomeAssistant, firmware: FakeFirmware, test_decoder: list) -> None:
    await setup_radio(hass, firmware, options={"whitelist": "0.3"})
    await firmware.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: bool(hass.config_entries.flow.async_progress_by_handler(DOMAIN)))
    flow = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_IGNORE},
        data={"unique_id": flow["context"]["unique_id"], "title": "ignored"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    # a later message neither offers it again nor creates entities
    await firmware.push(f"\x02{MS_0_3.replace('R=75', 'R=81')}\x03")
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
