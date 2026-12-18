"""Devices with the real client modules of pysignalduino: offer, entities, attributes, saved readings, timers."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import SOURCE_IGNORE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from pysignalduino import DecodedMessage
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.bus import MessageBus
from custom_components.signalduino_hub.const import DOMAIN, STORAGE_KEY
from custom_components.signalduino_hub.values import native_value, value_kind

from .fake_firmware import FakeFirmware
from .helpers import DMSG_0_3, MS_0_3, setup_radio, wait_for

TCM_ID = "CUL_TCM97001_92"
TX_TEMP = "TXA08473273C"  # CUL_TX 66: T 23.2
TX_HUM = "TXAE8473373C"  # CUL_TX 66: H 73.3


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
async def bus(hass: HomeAssistant) -> MessageBus:
    assert await async_setup_component(hass, DOMAIN, {})
    bus = get_bus(hass)
    bus._clock = Clock()
    return bus


def _msg(pid: str, dmsg: str, module: str) -> DecodedMessage:
    return DecodedMessage(pid, dmsg, "", "MS", -70.0, None, module)


def _publish(bus: MessageBus, pid: str, dmsg: str, module: str, *, auto_add: bool = False, later: float = 3) -> None:
    bus._clock.now += later  # type: ignore[attr-defined]
    bus.async_publish("Radio 1", _msg(pid, dmsg, module), auto_add=auto_add)


def _device_entry(device_id: str, module: str, model: str, options: dict[str, Any] | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"{model} {device_id}",
        unique_id=device_id,
        data={"kind": "device", "device_id": device_id, "module": module, "model": model, "protocol": "x"},
        options=options or {},
    )


def _states(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    registry = er.async_get(hass)
    result = {}
    for e in er.async_entries_for_config_entry(registry, entry.entry_id):
        state = hass.states.get(e.entity_id)
        result[e.unique_id.removeprefix(f"{entry.unique_id}_")] = state.state if state else e.disabled_by
    return result


async def test_new_device_is_offered_after_threshold(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    """CUL_TCM97001 has autocreateThreshold 2:180: the radio's first message alone is not enough."""
    radio = await setup_radio(hass, firmware, options={"whitelist": "0.3"})
    bus = get_bus(hass)
    await firmware.push(f"\x02{MS_0_3}\x03")
    await wait_for(lambda: TCM_ID in bus.last_device_message)
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)

    bus.async_publish(radio.title, _msg("0.3", DMSG_0_3, "CUL_TCM97001"))  # bus: not the same transmission
    await hass.async_block_till_done()
    bus._last.clear()
    bus.async_publish(radio.title, _msg("0.3", DMSG_0_3, "CUL_TCM97001"))
    await wait_for(lambda: bool(hass.config_entries.flow.async_progress_by_handler(DOMAIN)))
    flow = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    assert flow["step_id"] == "device_confirm"
    assert flow["context"]["unique_id"] == TCM_ID

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, TCM_ID), entry.entry_id)
    assert device is not None
    assert device.model == "NC_WS"
    assert device.manufacturer == "CUL_TCM97001"

    states = _states(hass, entry)
    # FHEM keeps "23.5" as text: the sensor gets a number
    assert states["temperature"] == "23.5"
    assert states["humidity"] == "43"
    assert states["battery"] == "off"
    assert states["batteryState"] == "off"
    assert states["state"] == er.RegistryEntryDisabler.INTEGRATION
    assert states["channel"] == er.RegistryEntryDisabler.INTEGRATION
    registry = er.async_get(hass)
    temp = registry.async_get_entity_id("sensor", DOMAIN, f"{TCM_ID}_temperature")
    assert hass.states.get(temp).attributes["unit_of_measurement"] == "°C"


async def test_auto_add(hass: HomeAssistant, bus: MessageBus) -> None:
    _publish(bus, "8", TX_TEMP, "CUL_TX", auto_add=True)
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 0  # threshold 2:180
    _publish(bus, "8", TX_TEMP, "CUL_TX", auto_add=True)
    await wait_for(lambda: len(hass.config_entries.async_entries(DOMAIN)) == 1)
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data["device_id"] == "66"
    assert entry.data["values"] == {"state": None, "temperature": None}
    assert _states(hass, entry)["temperature"] == "23.2"


async def test_threshold_window(hass: HomeAssistant, bus: MessageBus) -> None:
    _publish(bus, "8", TX_TEMP, "CUL_TX")
    _publish(bus, "8", TX_TEMP, "CUL_TX", later=200)  # 2 messages, but not within 180 s
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    _publish(bus, "8", TX_TEMP, "CUL_TX", later=60)
    await hass.async_block_till_done()
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_ignored_device(hass: HomeAssistant, bus: MessageBus) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_IGNORE}, data={"unique_id": "66", "title": "ignored"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    for _ in range(3):
        _publish(bus, "8", TX_TEMP, "CUL_TX")
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_attributes_are_used(hass: HomeAssistant, bus: MessageBus) -> None:
    """FHEM: define <name> CUL_TX 66 -1 -> attribute corr -1."""
    entry = _device_entry("66", "CUL_TX", "CUL_TX", {"attributes": {"corr": "-1"}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    _publish(bus, "8", TX_TEMP, "CUL_TX")
    await hass.async_block_till_done()
    assert _states(hass, entry)["temperature"] == "22.2"


async def test_attributes_options_flow(hass: HomeAssistant, bus: MessageBus) -> None:
    entry = _device_entry("3", "CUL_WS", "S300TH")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "device"
    assert result["description_placeholders"]["define_params"] == "corr1, corr2, corr3, corr4"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"attributes": "corr1"})
    assert result["errors"] == {"attributes": "invalid_attribute"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"attributes": "# S300TH\ncorr1 0.5\nstrangeTempDiff 5\n"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["attributes"] == {"corr1": "0.5", "strangeTempDiff": "5"}
    assert bus.context.devices["3"].attributes == {"corr1": "0.5", "strangeTempDiff": "5"}

    _publish(bus, "60", "K21380200", "CUL_WS")  # T 23.8 + 0.5
    await hass.async_block_till_done()
    assert _states(hass, entry)["temperature"] == "24.3"


async def test_readings_are_saved_and_restored(hass: HomeAssistant, hass_storage: dict[str, Any]) -> None:
    """CUL_TX sends temperature and humidity separately; the state needs both, also after a restart."""
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"devices": {"66": {"module": "CUL_TX", "readings": {"temperature": ["23.2", 900.0]}}}},
    }
    assert await async_setup_component(hass, DOMAIN, {})
    bus = get_bus(hass)
    bus._clock = Clock()
    entry = _device_entry("66", "CUL_TX", "CUL_TX")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    _publish(bus, "8", TX_HUM, "CUL_TX")
    await hass.async_block_till_done()
    assert bus.context.devices["66"].reading("state") == "T: 23.2 H: 73.3"

    saved = bus._data_to_save()["devices"]["66"]
    assert saved["module"] == "CUL_TX"
    assert saved["readings"]["humidity"][0] == "73.3"
    assert saved["readings"]["temperature"] == ["23.2", 900.0]


async def test_remove_device_forgets_it(hass: HomeAssistant, bus: MessageBus) -> None:
    entry = _device_entry("66", "CUL_TX", "CUL_TX")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    _publish(bus, "8", TX_TEMP, "CUL_TX")
    await hass.async_block_till_done()
    assert "66" in bus.context.devices
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "66" not in bus.context.devices
    for _ in range(2):
        _publish(bus, "8", TX_TEMP, "CUL_TX")
    await hass.async_block_till_done()
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN)  # offered again


async def test_module_timers(hass: HomeAssistant, bus: MessageBus) -> None:
    """SD_WS_Maverick sets a probe inactive after 360 s without messages."""
    entry = _device_entry("SD_WS_Maverick", "SD_WS_Maverick", "SD_WS_Maverick")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    clock = Clock(1_800_000_000.0)
    bus.context.clock = clock
    _publish(bus, "47", "P47#59959A695996A65A9566", "SD_WS_Maverick")
    await hass.async_block_till_done()
    record = bus.context.devices["SD_WS_Maverick"]
    assert "inactive" not in {record.reading("Sensor-1-food_state"), record.reading("Sensor-2-bbq_state")}
    clock.now += 400
    bus._run_timers()
    await hass.async_block_till_done()
    states = _states(hass, entry)
    assert "inactive" in {states.get("Sensor-1-food_state"), states.get("Sensor-2-bbq_state")}


async def test_device_diagnostics(hass: HomeAssistant, bus: MessageBus) -> None:
    from custom_components.signalduino_hub.diagnostics import async_get_config_entry_diagnostics

    entry = _device_entry("66", "CUL_TX", "CUL_TX", {"attributes": {"minsecs": "300"}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    _publish(bus, "8", TX_TEMP, "CUL_TX")
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["device"]["attributes"] == {"minsecs": "300"}
    assert result["device"]["readings"]["temperature"] == "23.2"


def test_value_kinds() -> None:
    assert native_value(value_kind("temperature", None), "23.5") == 23.5
    assert native_value(value_kind("temperature", None), "--") is None
    assert native_value(value_kind("state", None), "T: 1") == "T: 1"
    assert value_kind("temperature2", None).named
    assert value_kind("temp-food", None).unit == "°C"
    assert value_kind("current", None).unit == "A"  # Revolt
    assert value_kind("current", None, "CUL_EM", "EMWZ").unit == "kW"
    assert value_kind("total", None, "CUL_EM", "EMGZ").unit == "m³"
    assert value_kind("DEVTYPE", None).diagnostic


async def test_unadded_devices_are_forgotten(hass: HomeAssistant, bus: MessageBus) -> None:
    clock = Clock(1_800_000_000.0)
    bus.context.clock = clock
    entry = _device_entry("66", "CUL_TX", "CUL_TX")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    _publish(bus, "8", TX_TEMP, "CUL_TX")
    _publish(bus, "60", "K21380200", "CUL_WS")  # no entry
    assert set(bus.context.devices) == {"66", "3"}
    clock.now += 2 * 86400
    bus._run_timers()
    assert set(bus.context.devices) == {"66"}
