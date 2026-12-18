"""Phase 7: take over devices from FHEM (fhem.cfg + statefile)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, device_registry as dr

from custom_components.signalduino_hub import get_bus
from custom_components.signalduino_hub.const import DOMAIN

from .fake_firmware import FakeFirmware
from .helpers import setup_radio, wait_for
from .test_switching import _entity, _sent

CFG = """define sduino SIGNALduino 192.168.1.20:23
define WZ_Rollo SOMFY 8AE785 A0 0010
attr WZ_Rollo room Wohnzimmer,Rollos
attr WZ_Rollo alias Rollladen Wohnzimmer
attr WZ_Rollo drive-down-time-to-close 20
attr WZ_Rollo IODev sduino
define Steckdose IT F0FFFFFF0F 0F F0
attr Steckdose icon light
define Kaputt IT 123
define unknown SIGNALduino_un
"""
STATE = """setstate WZ_Rollo 2026-12-01 10:00:00 rolling_code 00A3
setstate WZ_Rollo 2026-12-01 10:00:00 enc_key A5
setstate WZ_Rollo 2026-12-01 10:00:00 position open
"""


UPLOAD = "custom_components.signalduino_hub.config_flow.process_uploaded_file"
CFG_ID = "0c9a5b3e8a3b4c5d9e1f2a3b4c5d6e7f"
SAVE_ID = "1d0b6c4f9b4c4d6e8f2a3b4c5d6e7f80"


def _uploads(tmp_path: Path) -> object:
    """file_upload: CFG_ID and SAVE_ID are the two FHEM files."""
    (tmp_path / CFG_ID).write_text(CFG)
    (tmp_path / SAVE_ID).write_text(STATE)

    @contextmanager
    def _process(_hass: HomeAssistant, file_id: str) -> Iterator[Path]:
        yield tmp_path / file_id

    return patch(UPLOAD, _process)


async def _start(hass: HomeAssistant, tmp_path: Path, user_input: dict | None = None) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "fhem_import"})
    assert result["step_id"] == "fhem_import"
    with _uploads(tmp_path):
        return await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input if user_input is not None else {"fhem_cfg": CFG_ID, "fhem_statefile": SAVE_ID}
        )


async def test_fhem_import(hass: HomeAssistant, firmware: FakeFirmware, tmp_path: Path) -> None:
    await setup_radio(hass, firmware)
    result = await _start(hass, tmp_path)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "fhem_select"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"devices": ["SOMFY_8AE785"]})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "fhem_import_done"
    placeholders = result["description_placeholders"]
    assert placeholders["count"] == "1"
    assert placeholders["radios"] == "sduino (192.168.1.20:23)"
    assert placeholders["not_ported"] == "unknown (SIGNALduino_un)"
    assert "Kaputt" in placeholders["errors"]
    await hass.async_block_till_done()

    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "SOMFY_8AE785")
    assert entry is not None
    assert entry.title == "Rollladen Wohnzimmer"
    assert entry.data["definition"] == "8AE785 A0 0010"
    assert "fhem_room" not in entry.data  # used once
    assert entry.options == {"attributes": {"drive-down-time-to-close": "20"}}
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "SOMFY_8AE785"), entry.entry_id)
    assert device.area_id == ar.async_get(hass).async_get_area_by_name("Wohnzimmer").id

    # the rolling code of FHEM's statefile goes on
    record = get_bus(hass).context.get("SOMFY_8AE785")
    assert record.reading("rolling_code") == "00A3"
    cover = _entity(hass, "cover", "SOMFY_8AE785_cover")
    await hass.services.async_call("cover", "close_cover", {"entity_id": cover}, blocking=True)
    await wait_for(lambda: len(_sent(firmware)) == 1)
    assert record.reading("enc_key") == "A6"
    assert record.reading("rolling_code") == "00A4"

    # again: only the device that is not set up yet is offered
    result = await _start(hass, tmp_path, {"fhem_cfg": CFG_ID})
    assert result["step_id"] == "fhem_select"
    options = result["data_schema"].schema["devices"].config["options"]
    assert [o["value"] for o in options] == ["IT_F0FFFFFF0F"]


async def test_fhem_import_pasted_raw_definition(hass: HomeAssistant, tmp_path: Path) -> None:
    """FHEMWEB "Raw definition" (list -r): define, attr and setstate lines of one device."""
    raw = "define WZ_Rollo SOMFY 8AE785 A0 0010\nattr WZ_Rollo alias Rollladen\n" + STATE
    result = await _start(hass, tmp_path, {"fhem_text": raw})
    assert result["step_id"] == "fhem_select"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"devices": ["SOMFY_8AE785"]})
    assert result["reason"] == "fhem_import_done"
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "SOMFY_8AE785")
    assert entry is not None and entry.title == "Rollladen"
    assert get_bus(hass).context.get("SOMFY_8AE785").reading("rolling_code") == "00A3"


async def test_fhem_import_needs_input(hass: HomeAssistant, tmp_path: Path) -> None:
    result = await _start(hass, tmp_path, {"fhem_text": "  "})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "fhem_nothing_given"}
