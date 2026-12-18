"""A fake SIGNALduino firmware in memory (the HA test harness blocks sockets).

``Transport.open`` is patched in conftest: a transport whose port belongs to a
FakeFirmware gets an in-memory reader and writer to it.
"""

from __future__ import annotations

import asyncio
import itertools
from typing import Any

VERSION = "V 3.5.4 SIGNALduino cc1101 (R: B4) - compiled at Dec 18 2026 10:00:00"

ANSWERS: dict[str, str] = {
    "V": VERSION,
    "P": "OK",
    "?": "? Use one of V R t X F S P C r W x e w CV WR ",
    "C0DnF": "C0Dn11=10B07157C43023B900070018146C070091",
    "C3E": "C3E = 00 84 00 00 00 00 00 00",
    "CG": "MS=1;MU=1;MC=1;Mred=1",
    "R": "1234",
    "t": "90061",
    "C10": "C10 = 57",
}

FIRMWARES: dict[int, FakeFirmware] = {}
_PORTS = itertools.count(40000)


class _Writer:
    def __init__(self, fw: FakeFirmware, reader: asyncio.StreamReader) -> None:
        self._fw = fw
        self._reader = reader
        self._buffer = b""
        self._closed = False

    def write(self, data: bytes) -> None:
        if self._closed:
            raise ConnectionError("closed")
        self._buffer += data
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            self._fw.handle(line.decode("latin-1").strip(), self._reader)

    async def drain(self) -> None:
        await asyncio.sleep(0)

    def is_closing(self) -> bool:
        return self._closed

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._reader.feed_eof()

    async def wait_closed(self) -> None:
        return None

    def get_extra_info(self, name: str, default: Any = None) -> Any:
        return default


class FakeFirmware:
    def __init__(self, answers: dict[str, str] | None = None) -> None:
        self.answers = dict(ANSWERS if answers is None else answers)
        self.received: list[str] = []
        self.port = next(_PORTS)
        self.connections = 0
        self._readers: list[asyncio.StreamReader] = []
        self.writers: list[_Writer] = []

    async def start(self) -> None:
        FIRMWARES[self.port] = self

    async def stop(self) -> None:
        for writer in self.writers:
            writer.close()
        FIRMWARES.pop(self.port, None)

    def connect(self) -> tuple[asyncio.StreamReader, _Writer]:
        self.connections += 1
        reader = asyncio.StreamReader()
        writer = _Writer(self, reader)
        self._readers.append(reader)
        self.writers.append(writer)
        return reader, writer

    def handle(self, text: str, reader: asyncio.StreamReader) -> None:
        self.received.append(text)
        answer = text if text.startswith(("SR;", "SM;", "SC;", "SN;")) else self.answers.get(text)
        if answer is not None:
            reader.feed_data(answer.encode("latin-1") + b"\r\n")

    def disconnect(self) -> None:
        for writer in self.writers:
            writer.close()

    async def push(self, line: str) -> None:
        for reader, writer in zip(self._readers, self.writers, strict=True):
            if not writer.is_closing():
                reader.feed_data(line.encode("latin-1") + b"\r\n")
        await asyncio.sleep(0)
