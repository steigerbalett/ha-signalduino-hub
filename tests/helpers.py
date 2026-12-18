"""Helpers for the tests."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.signalduino_hub.const import CONF_CONNECTION, CONF_KIND, CONNECTION_TCP, DOMAIN, KIND_RADIO

from .fake_firmware import FakeFirmware

MS_0_3 = "MS;P2=463;P3=-1957;P5=-3906;P6=-9157;D=26232523252525232323232323252323232323232325252523252325252323252325232525;CP=2;SP=6;R=75;"
DMSG_0_3 = "s5C080EB2B000"


async def wait_for(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


async def setup_radio(
    hass: HomeAssistant, fw: FakeFirmware, *, title: str = "Radio 1", options: dict | None = None
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=title,
        unique_id=f"127.0.0.1:{fw.port}",
        data={CONF_KIND: KIND_RADIO, CONF_CONNECTION: CONNECTION_TCP, "host": "127.0.0.1", "port": fw.port},
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hub = entry.runtime_data
    await wait_for(lambda: hub.available)
    await wait_for(lambda: hub.sd.info.cc1101_config is not None)
    await hass.async_block_till_done()
    return entry
