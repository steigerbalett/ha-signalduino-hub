"""Services."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest

from custom_components.signalduino_hub.const import DOMAIN

from .fake_firmware import FakeFirmware
from .helpers import setup_radio, wait_for


async def test_send_msg(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    result = await hass.services.async_call(
        DOMAIN,
        "send_msg",
        {"config_entry_id": entry.entry_id, "message": "P0#0101#R3#C500"},
        blocking=True,
        return_response=True,
    )
    assert result == {"command": "SR;R=3;P0=500;P1=-8000;P2=-3500;P3=-1500;D=0103020302;"}
    await wait_for(lambda: result["command"] in firmware.received)


async def test_send_raw_and_get(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    await hass.services.async_call(
        DOMAIN, "send_raw", {"config_entry_id": entry.entry_id, "command": "CDR"}, blocking=True
    )
    await wait_for(lambda: "CDR" in firmware.received)
    result = await hass.services.async_call(
        DOMAIN, "get", {"config_entry_id": entry.entry_id, "command": "uptime"}, blocking=True, return_response=True
    )
    assert result == {"result": "1 01:01:01"}


async def test_set_cc1101(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    result = await hass.services.async_call(
        DOMAIN,
        "set_cc1101",
        {"config_entry_id": entry.entry_id, "frequency": 868.3, "bandwidth": 58, "sensitivity": 8},
        blocking=True,
        return_response=True,
    )
    assert result == {"frequency": "868.300", "bandwidth": 58}
    await wait_for(lambda: "W1F91" in firmware.received)
    assert firmware.received.index("W0F21") < firmware.received.index("W12f7") < firmware.received.index("W1F91")


async def test_unknown_rfmode(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "set_cc1101", {"config_entry_id": entry.entry_id, "rfmode": "Nope"}, blocking=True
        )


async def test_rfmode_lacrosse(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    await hass.services.async_call(
        DOMAIN, "set_cc1101", {"config_entry_id": entry.entry_id, "rfmode": "Lacrosse_mode1"}, blocking=True
    )
    await wait_for(lambda: "WS34" in firmware.received[5:])
    assert "CDW" in firmware.received
    assert entry.runtime_data.sd.info.rfmode == "Lacrosse_mode1"


async def test_wrong_entry(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    await setup_radio(hass, firmware)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "send_raw", {"config_entry_id": "nope", "command": "CG"}, blocking=True)


async def test_not_connected(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    await firmware.stop()
    await wait_for(lambda: not entry.runtime_data.available)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "send_raw", {"config_entry_id": entry.entry_id, "command": "CG"}, blocking=True
        )


async def test_services_need_admin(hass: HomeAssistant, firmware: FakeFirmware, hass_read_only_user) -> None:
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    entry = await setup_radio(hass, firmware)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "send_raw",
            {"config_entry_id": entry.entry_id, "command": "CG"},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
