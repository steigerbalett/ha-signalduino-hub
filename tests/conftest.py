"""Fixtures: a fake SIGNALduino firmware on a local port, short timers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from bleak_retry_connector import bleak_manager
import habluetooth.util
from pysignalduino import Signalduino, Transport
import pytest

from .fake_firmware import FIRMWARES, FakeFirmware

# Bluetooth adapter like the fixture of pytest-homeassistant-custom-component
BLUETOOTH_ADAPTERS = {
    "hci0": {
        "address": "00:00:00:00:00:01",
        "hw_version": "usb:v1D6Bp0246d053F",
        "passive_scan": False,
        "sw_version": "homeassistant",
        "manufacturer": "ACME",
        "product": "Bluetooth Adapter 5.0",
        "product_id": "aa01",
        "vendor_id": "cc01",
    },
}


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters() -> Iterator[None]:
    """Mock the Bluetooth adapters, replaces the fixture of pytest-homeassistant-custom-component.

    That fixture patches habluetooth.util.recover_adapter, which habluetooth 10 replaced by
    recover_adapter_with_result, so every test failed at setup. This one patches the function
    the installed habluetooth has, so it works with old and new versions.
    """
    bleak_manager.get_global_bluez_manager_with_timeout._has_dbus_socket = False
    recover = (
        "recover_adapter_with_result" if hasattr(habluetooth.util, "recover_adapter_with_result") else "recover_adapter"
    )
    with ExitStack() as stack:
        # the Bluetooth management API is unavailable, as on CI and most dev machines
        stack.enter_context(
            patch(
                "habluetooth.channels.bluez.MGMTBluetoothCtl.setup",
                AsyncMock(side_effect=OSError),
            )
        )
        stack.enter_context(patch(f"habluetooth.util.{recover}"))
        stack.enter_context(patch("bluetooth_auto_recovery.recover_adapter"))
        stack.enter_context(patch("bluetooth_adapters.systems.platform.system", return_value="Linux"))
        stack.enter_context(patch("bluetooth_adapters.systems.linux.LinuxAdapters.refresh"))
        stack.enter_context(
            patch(
                "bluetooth_adapters.systems.linux.LinuxAdapters.adapters",
                BLUETOOTH_ADAPTERS,
            )
        )
        yield


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components in every test."""
    return


@pytest.fixture(autouse=True)
def fast_signalduino(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in (
        ("INIT_WAIT_XQ", 0.01),
        ("INIT_WAIT", 0.02),
        ("CMD_TIMEOUT", 0.5),
        ("KEEPALIVE_TIMEOUT", 30.0),
        ("WRITEQUEUE_NEXT", 0.001),
        ("WRITEQUEUE_TIMEOUT", 0.2),
        ("RECONNECT_DELAY", 0.05),
    ):
        monkeypatch.setattr(Signalduino, name, value)
    monkeypatch.setattr("custom_components.signalduino_hub.config_flow.CONNECT_TIMEOUT", 1.0)

    async def fake_open(self: Transport):  # type: ignore[no-untyped-def]
        fw = FIRMWARES.get(self.port)
        if fw is None or self.host != "127.0.0.1":
            raise ConnectionRefusedError(f"no fake firmware on {self}")
        return fw.connect()

    monkeypatch.setattr(Transport, "open", fake_open)


@pytest.fixture
async def firmware() -> AsyncIterator[FakeFirmware]:
    fw = FakeFirmware()
    await fw.start()
    yield fw
    await fw.stop()


@pytest.fixture
async def firmware2() -> AsyncIterator[FakeFirmware]:
    fw = FakeFirmware()
    await fw.start()
    yield fw
    await fw.stop()
