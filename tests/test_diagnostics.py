from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.signalduino_hub.diagnostics import async_get_config_entry_diagnostics

from .fake_firmware import FakeFirmware
from .helpers import MS_0_3, setup_radio, wait_for


async def test_diagnostics(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware, options={"whitelist": "0.3"})
    await firmware.push(f"\x02{MS_0_3}\x03")
    await firmware.push("\x02MS;P0=100;P1=-200;P2=300;D=0101010101;CP=0;SP=1;\x03")
    await wait_for(lambda: entry.runtime_data.received == 1 and entry.runtime_data.sd.parser.unknown_messages)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["data"]["host"] == "**REDACTED**"
    assert diag["radio"]["info"]["cc1101_available"] is True
    assert diag["radio"]["protocols"]["source"]["commit"].startswith("8b71e51")
    assert diag["recent_messages"][0]["dmsg"] == "s5C080EB2B000"
    assert diag["radio"]["undecoded_messages"][0].startswith("MS;P0=100")
