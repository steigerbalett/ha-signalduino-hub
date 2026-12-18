"""Fixtures: a fake SIGNALduino firmware on a local port, short timers."""

from __future__ import annotations

from collections.abc import AsyncIterator

from pysignalduino import Signalduino, Transport
import pytest

from .fake_firmware import FIRMWARES, FakeFirmware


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
