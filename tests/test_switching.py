"""Phase 4: devices that send and switch (switch, light, button, event, send_command, define flow)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pysignalduino import DecodedMessage
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.const import DOMAIN

from .fake_firmware import FakeFirmware
from .helpers import setup_radio, wait_for


def _entry(
    device_id: str, module: str, model: str, definition: str, options: dict[str, Any] | None = None
) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"{model} {device_id}",
        unique_id=device_id,
        data={
            "kind": "device",
            "device_id": device_id,
            "module": module,
            "model": model,
            "protocol": "",
            "definition": definition,
        },
        options=options or {},
    )


async def _add(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _entity(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id, unique_id
    return entity_id


def _sent(fw: FakeFirmware) -> list[str]:
    return [line for line in fw.received if line.startswith(("SR;", "SM;", "SC;", "SN;"))]


async def test_define_flow_and_switch(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "device_add"})
    assert result["step_id"] == "device_add"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"module": "IT", "definition": "F0FF"})
    assert result["errors"] == {"definition": "invalid_definition"}
    assert "wrong" in result["description_placeholders"]["error"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"module": "IT", "definition": "F0FFFFFF0F  0F F0"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["device_id"] == "IT_F0FFFFFF0F"
    assert result["data"]["definition"] == "F0FFFFFF0F 0F F0"
    await hass.async_block_till_done()

    switch = _entity(hass, "switch", "IT_F0FFFFFF0F_switch")
    assert hass.states.get(switch).state == "unknown"
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 1)
    assert _sent(firmware)[0].startswith("SR;R=6;")
    assert hass.states.get(switch).state == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch}, blocking=True)
    assert hass.states.get(switch).state == "off"
    # the same code received from the remote: the switch follows it
    get_bus(hass).async_publish("Radio 1", DecodedMessage("3", "i455511", "", "MS", -60.0, None, "IT"))
    await hass.async_block_till_done()
    assert hass.states.get(switch).state == "on"

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "device_add"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"module": "IT", "definition": "F0FFFFFF0F 0F F0"}
    )
    assert result["reason"] == "already_configured"


async def test_light_dims_to_device_levels(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry(
        "IT_V3_2ddd8001", "IT", "IT", "01011011101110110000000000 0 0001", {"attributes": {"model": "itdimmer"}}
    )
    await _add(hass, entry)
    light = _entity(hass, "light", "IT_V3_2ddd8001_light")
    await hass.services.async_call("light", "turn_on", {"entity_id": light, "brightness": 130}, blocking=True)
    state = hass.states.get(light)
    assert state.state == "on"
    assert state.attributes["brightness"] == 128  # dim50% (the nearest of 6.25 % steps)
    assert get_bus(hass).context.devices["IT_V3_2ddd8001"].reading("state") == "dim50%"
    await hass.services.async_call("light", "turn_off", {"entity_id": light}, blocking=True)
    assert hass.states.get(light).state == "off"
    # the dim buttons are there, but disabled
    entry_ids = {e.unique_id: e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert entry_ids["IT_V3_2ddd8001_set_dimup"].disabled_by is not None


async def test_remote_button_event_and_buttons(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry("SD_BELL_154FFF", "SD_BELL", "FreeTec_PE-6946", "32 154FFF")
    await _add(hass, entry)
    event = _entity(hass, "event", "SD_BELL_154FFF_button_press")
    ring = _entity(hass, "button", "SD_BELL_154FFF_set_ring")
    await hass.services.async_call("button", "press", {"entity_id": ring}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 1)
    assert hass.states.get(event).state == "unknown"  # sent by Home Assistant: no event
    get_bus(hass).async_publish("Radio 1", DecodedMessage("32", "P32#154FFF", "", "MS", -60.0, None, "SD_BELL"))
    await hass.async_block_till_done()
    state = hass.states.get(event)
    assert state.attributes["event_type"] == "ring"
    assert get_bus(hass).last_radio["SD_BELL_154FFF"] == "Radio 1"


async def test_smoke_alarm_never_sends(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    entry = _entry("FLAMINGO_32E44F", "FLAMINGO", "FA21RF", "32E44F FA21RF")
    await _add(hass, entry)
    bus = get_bus(hass)
    bus.async_publish("Radio 1", DecodedMessage("13", "P13#32E44F", "", "MS", -60.0, None, "FLAMINGO"))
    await hass.async_block_till_done()
    smoke = _entity(hass, "binary_sensor", "FLAMINGO_32E44F_state")
    assert hass.states.get(smoke).state == "on"
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "FLAMINGO_32E44F_switch") is None
    reset = _entity(hass, "button", "FLAMINGO_32E44F_set_Counterreset")
    before = list(firmware.received)
    await hass.services.async_call("button", "press", {"entity_id": reset}, blocking=True)
    assert firmware.received == before
    assert bus.context.devices["FLAMINGO_32E44F"].reading("alarmcounter") == 0
    with pytest.raises(ServiceValidationError):
        await bus.async_send("FLAMINGO_32E44F", "Testalarm")
    assert firmware.received == before


async def test_send_command_service(hass: HomeAssistant, firmware: FakeFirmware, hass_read_only_user: MockUser) -> None:
    radio = await setup_radio(hass, firmware)
    entry = _entry("FS20_bf2501", "FS20", "FS20", "bf25 01")
    await _add(hass, entry)
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "FS20_bf2501"), entry.entry_id)
    assert device is not None
    response = await hass.services.async_call(
        DOMAIN,
        "send_command",
        {"device_id": device.id, "command": "on-for-timer", "arguments": ["60"], "radio": radio.entry_id},
        blocking=True,
        return_response=True,
    )
    assert response is not None
    assert response["commands"][0].startswith("SR;")
    assert get_bus(hass).context.devices["FS20_bf2501"].reading("state") == "on-for-timer 60"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "send_command", {"device_id": device.id, "command": "nonsense"}, blocking=True
        )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "send_command", {"device_id": "nope", "command": "on"}, blocking=True)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "send_command",
            {"device_id": device.id, "command": "on"},
            blocking=True,
            context=hass_read_only_user_context(hass_read_only_user),
        )


def hass_read_only_user_context(user: MockUser) -> Any:
    from homeassistant.core import Context

    return Context(user_id=user.id)


async def test_no_radio(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, DOMAIN, {})
    entry = _entry("RSL_74A400_1_1", "SD_RSL", "SD_RSL", "74A400_1_1")
    await _add(hass, entry)
    switch = _entity(hass, "switch", "RSL_74A400_1_1_switch")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)


async def test_options_send_radio_and_sd_ut_model(
    hass: HomeAssistant, firmware: FakeFirmware, firmware2: FakeFirmware
) -> None:
    await setup_radio(hass, firmware)
    radio2 = await setup_radio(hass, firmware2, title="Radio 2")
    entry = _entry("RSL_74A400_1_1", "SD_RSL", "SD_RSL", "74A400_1_1")
    await _add(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "device"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"attributes": "RSLrepetition 3", "send_radio": "Radio 2"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["send_radio"] == "Radio 2"
    await hass.async_block_till_done()
    switch = _entity(hass, "switch", "RSL_74A400_1_1_switch")
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    await wait_for(lambda: len(_sent(firmware2)) == 1)
    assert _sent(firmware) == []
    assert "R=3;" in _sent(firmware2)[0]
    assert radio2.runtime_data is not None

    # SD_UT: a message no model fits -> choose the model in the options of the unknown device
    bus = get_bus(hass)
    bus.async_publish("Radio 1", DecodedMessage("34", "P34#FFF8C", "", "MS", -60.0, None, "SD_UT"))
    unknown = _entry("unknown_please_select_model", "SD_UT", "unknown", "unknown")
    await _add(hass, unknown)
    result = await hass.config_entries.options.async_init(unknown.entry_id)
    schema_keys = [str(k) for k in result["data_schema"].schema]
    assert "select_model" in schema_keys
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"attributes": "", "select_model": "QUIGG_DMV"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "QUIGG_DMV_FFF")
    assert new is not None
    assert new.data["definition"] == "QUIGG_DMV FFF"
