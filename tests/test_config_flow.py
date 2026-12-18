"""Config flow: TCP, serial, zeroconf, options, reconfigure."""

from __future__ import annotations

from ipaddress import ip_address
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import pytest

from custom_components.signalduino_hub.config_flow import CannotConnect, parse_ports
from custom_components.signalduino_hub.const import DOMAIN

from .fake_firmware import FakeFirmware
from .helpers import setup_radio

PROBE = "custom_components.signalduino_hub.config_flow.async_probe"


async def test_tcp(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    with patch("custom_components.signalduino_hub.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "127.0.0.1", "port": str(firmware.port)}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"kind": "radio", "connection": "tcp", "host": "127.0.0.1", "port": firmware.port}
    assert result["title"] == f"SIGNALduino 127.0.0.1:{firmware.port}"


async def test_tcp_cannot_connect(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    with patch(PROBE, side_effect=CannotConnect):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "192.0.2.1", "port": "23"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect_ports"}
    assert result["description_placeholders"] == {"ports": "23"}


async def test_tcp_several_ports(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "192.0.2.1", "port": "23,x"})
    assert result["errors"] == {"port": "invalid_ports"}
    with (
        patch(PROBE, return_value="V 4.0"),
        patch("custom_components.signalduino_hub.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "192.0.2.1", "port": "23-25, 26"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    ports = sorted(e.data["port"] for e in hass.config_entries.async_entries(DOMAIN))
    assert ports == [23, 24, 25, 26]
    # again: the configured ports are left out
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "tcp"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "192.0.2.1", "port": "23-26"})
    assert result["reason"] == "already_configured"


def test_parse_ports() -> None:
    assert parse_ports("23") == [23]
    assert parse_ports("23,24;25 , 23") == [23, 24, 25]
    assert parse_ports("23, 231-233") == [23, 231, 232, 233]
    for bad in ("", "0", "26-23", "1-100", "x"):
        with pytest.raises(ValueError):
            parse_ports(bad)


async def test_serial(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "serial"})
    with (
        patch(PROBE, return_value="V 3.5.4 SIGNALduino"),
        patch("custom_components.signalduino_hub.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"serial_port": "/dev/ttyUSB0", "baudrate": 57600}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["serial_port"] == "/dev/ttyUSB0"


def _zeroconf(port: int = 24, radio: str = "2") -> ZeroconfServiceInfo:
    return ZeroconfServiceInfo(
        ip_address=ip_address("192.168.1.20"),
        ip_addresses=[ip_address("192.168.1.20")],
        port=port,
        hostname="signal-esp32-b06cd4.local.",
        type="_signalduino._tcp.local.",
        name="SIGNAL-ESP32-B06CD4 Keller._signalduino._tcp.local.",
        properties={"radio": radio, "name": "Keller", "cc1101": "1", "fw": "4.0.12", "board": "ESP32"},
    )


async def test_zeroconf(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_ZEROCONF}, data=_zeroconf())
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"
    assert result["description_placeholders"]["name"] == "SIGNAL-ESP32-B06CD4 Keller"
    with (
        patch(PROBE, return_value="V 3.5.4 SIGNALESP"),
        patch("custom_components.signalduino_hub.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "signal-esp32-b06cd4-2"
    assert result["data"]["port"] == 24

    # same radio, new address: the entry is updated
    with patch("custom_components.signalduino_hub.async_setup_entry", return_value=True):
        info = _zeroconf()
        info.ip_address = ip_address("192.168.1.21")
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info)
    assert result["type"] is FlowResultType.ABORT
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data["host"] == "192.168.1.21"


async def test_options(hass: HomeAssistant, firmware: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "whitelist": "0.3",
            "blacklist": "",
            "max_mu_msg_repeat": 4,
            "double_msg_check_ids": "",
            "cc1101_frequency": 868.3,
            "auto_add_devices": True,
            "hide_undecoded": True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["auto_add_devices"] is True
    # reloaded with the new whitelist
    assert entry.runtime_data.sd.parser.id_lists.ms == ["0.3"]
    assert entry.runtime_data.sd.cc1101_frequency == 868.3


async def test_reconfigure(hass: HomeAssistant, firmware: FakeFirmware, firmware2: FakeFirmware) -> None:
    entry = await setup_radio(hass, firmware)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": firmware2.port}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["port"] == firmware2.port
