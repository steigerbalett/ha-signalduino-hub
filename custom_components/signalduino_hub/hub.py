"""One radio: the pysignalduino connection of a config entry."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pysignalduino import DecodedMessage, DeviceState, Protocols, Signalduino, Transport

from .bus import MessageBus
from .const import (
    CONF_AUTO_ADD,
    CONF_BAUDRATE,
    CONF_BLACKLIST,
    CONF_CC1101_FREQUENCY,
    CONF_CONNECTION,
    CONF_DOUBLE_MSG_CHECK_IDS,
    CONF_HIDE_UNDECODED,
    CONF_MAX_MU_MSG_REPEAT,
    CONF_SERIAL_PORT,
    CONF_WHITELIST,
    CONNECTION_SERIAL,
    DEFAULT_AUTO_ADD,
    DEFAULT_BAUDRATE,
    DEFAULT_CC1101_FREQUENCY,
    DEFAULT_HIDE_UNDECODED,
    DEFAULT_MAX_MU_MSG_REPEAT,
    SIGNAL_RADIO_UPDATE,
)

_LOGGER = logging.getLogger(__name__)

RATE_WINDOW = 60.0  # messages per minute


def transport_from_data(data: dict[str, Any]) -> Transport:
    if data.get(CONF_CONNECTION) == CONNECTION_SERIAL:
        return Transport(serial_port=data[CONF_SERIAL_PORT], baudrate=data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE))
    return Transport(host=data[CONF_HOST], port=data[CONF_PORT])


def signalduino_options(options: dict[str, Any]) -> dict[str, Any]:
    """Keyword arguments of Signalduino from the entry options (FHEM attributes)."""
    return {
        "whitelist": options.get(CONF_WHITELIST, ""),
        "blacklist": options.get(CONF_BLACKLIST, ""),
        "max_mu_msg_repeat": int(options.get(CONF_MAX_MU_MSG_REPEAT, DEFAULT_MAX_MU_MSG_REPEAT)),
        "double_msg_check_ids": options.get(CONF_DOUBLE_MSG_CHECK_IDS, ""),
        "cc1101_frequency": float(options.get(CONF_CC1101_FREQUENCY, DEFAULT_CC1101_FREQUENCY)),
    }


class RadioHub:
    """A SIGNALduino radio, its counters and the listeners of its entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, bus: MessageBus, protocols: Protocols) -> None:
        self.hass = hass
        self.entry = entry
        self.bus = bus
        self.title = entry.title
        self._times: deque[float] = deque()
        self.unknown_listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self.received = 0  # messages this radio dispatched
        self.duplicates = 0  # of them already received by another radio
        self.sd = Signalduino(
            transport_from_data(dict(entry.data)),
            name=entry.title,
            protocols=protocols,
            on_message=self._on_message,
            on_unknown=self._on_unknown,
            on_event=self._on_event,
            on_state=self._on_state,
            on_info=self._on_info,
            **signalduino_options(dict(entry.options)),
        )

    @property
    def signal(self) -> str:
        return SIGNAL_RADIO_UPDATE.format(self.entry.entry_id)

    @property
    def available(self) -> bool:
        return self.sd.state == DeviceState.INITIALIZED

    async def async_start(self) -> None:
        self.bus.register_radio(self)
        await self.sd.start()

    async def async_stop(self) -> None:
        self.bus.unregister_radio(self)
        await self.sd.stop()

    def messages_per_minute(self) -> int:
        now = time.monotonic()
        while self._times and now - self._times[0] > RATE_WINDOW:
            self._times.popleft()
        return len(self._times)

    @callback
    def _update(self) -> None:
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def _on_message(self, msg: DecodedMessage) -> None:
        self.received += 1
        self._times.append(time.monotonic())
        auto_add = bool(self.entry.options.get(CONF_AUTO_ADD, DEFAULT_AUTO_ADD))
        if not self.bus.async_publish(self.title, msg, auto_add=auto_add):
            self.duplicates += 1
        elif not self.bus.has_device_module(msg):
            # no device module for this protocol yet: show it on the event entity
            self._fire_unknown(
                "dmsg",
                {
                    "protocol": msg.protocol_id,
                    "dmsg": msg.dmsg,
                    "rssi": msg.rssi,
                    "module": msg.clientmodule,
                    "rmsg": msg.rmsg,
                },
            )
        self._update()

    @callback
    def _on_unknown(self, rmsg: str) -> None:
        if self.entry.options.get(CONF_HIDE_UNDECODED, DEFAULT_HIDE_UNDECODED):
            return  # noise of the receiver: only in the diagnostics (last 25 undecoded messages)
        self._fire_unknown("undecoded", {"rmsg": rmsg})

    def _fire_unknown(self, event_type: str, data: dict[str, Any]) -> None:
        for listener in list(self.unknown_listeners):
            listener(event_type, data)

    @callback
    def _on_event(self, event: str) -> None:
        _LOGGER.info("%s: %s", self.title, event)

    @callback
    def _on_state(self, state: DeviceState) -> None:
        _LOGGER.debug("%s: state %s", self.title, state)
        self._update()

    @callback
    def _on_info(self) -> None:
        self._update()
