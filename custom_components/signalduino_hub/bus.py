"""Messages of all radios: duplicate filter across radios and device management.

Each radio filters repeats of its own messages (FHEM's SD_Message::Dispatch in
pysignalduino). A device in range of two or more radios is still heard by each
of them; the bus lets only the first copy through and notes which radios heard
it. Then the client module decoders of pysignalduino turn the dmsg into
devices, and the bus sends their values to the device entries, offers new
devices or adds them by itself.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_INTEGRATION_DISCOVERY
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pysignalduino import DecodedMessage, devices
from pysignalduino.devices import DeviceMessage

from .const import (
    CONF_DEVICE_ID,
    CONF_KIND,
    CONF_MODEL,
    CONF_MODULE,
    CONF_PROTOCOL,
    CROSS_RADIO_WINDOW,
    DOMAIN,
    EVENT_MESSAGE,
    KIND_DEVICE,
    SIGNAL_DEVICE_MESSAGE,
)

_LOGGER = logging.getLogger(__name__)

RECENT_MESSAGES = 50


@dataclass
class Reception:
    """One transmission and the radios that received it."""

    message: DecodedMessage
    first_radio: str
    time: float
    radios: dict[str, float | None] = field(default_factory=dict)  # radio title -> RSSI


class MessageBus:
    """Domain-wide: one per Home Assistant instance."""

    def __init__(self, hass: HomeAssistant, clock: Callable[[], float] = time.monotonic) -> None:
        self.hass = hass
        self._clock = clock
        self._last: dict[tuple[str, str], Reception] = {}
        self.recent: deque[dict[str, Any]] = deque(maxlen=RECENT_MESSAGES)
        self._offered: set[str] = set()
        # last message of each device, so a device added later shows its values at once
        self.last_device_message: dict[str, DeviceMessage] = {}

    def _expire(self, now: float) -> None:
        old = [key for key, rec in self._last.items() if now - rec.time > CROSS_RADIO_WINDOW]
        for key in old:
            del self._last[key]

    @callback
    def async_publish(self, radio: str, msg: DecodedMessage, *, auto_add: bool = False) -> bool:
        """A radio dispatched a message. Returns False if another radio had it already."""
        now = self._clock()
        self._expire(now)
        key = (msg.protocol_id, msg.dmsg)
        known = self._last.get(key)
        if known is not None:
            known.radios[radio] = msg.rssi
            _LOGGER.debug("%s: %s already received by %s", radio, msg.dmsg, known.first_radio)
            return False
        self._last[key] = Reception(msg, radio, now, {radio: msg.rssi})

        self.recent.append(
            {"radio": radio, "protocol": msg.protocol_id, "dmsg": msg.dmsg, "rssi": msg.rssi, "rmsg": msg.rmsg}
        )
        self.hass.bus.async_fire(
            EVENT_MESSAGE,
            {
                "radio": radio,
                "protocol": msg.protocol_id,
                "dmsg": msg.dmsg,
                "rssi": msg.rssi,
                "module": msg.clientmodule,
            },
        )
        for device in devices.decode(msg):
            self._device_message(device, auto_add)
        return True

    def has_device_module(self, msg: DecodedMessage) -> bool:
        return (msg.clientmodule or "") in devices.modules()

    def _device_message(self, device: DeviceMessage, auto_add: bool) -> None:
        self.last_device_message[device.device_id] = device
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device.device_id)
        if entry is not None:
            if entry.source != SOURCE_IGNORE and entry.disabled_by is None:
                async_dispatcher_send(self.hass, SIGNAL_DEVICE_MESSAGE.format(device.device_id), device)
            return
        if device.device_id in self._offered:
            return
        self._offered.add(device.device_id)
        _LOGGER.info("new device %s (%s, protocol %s)", device.device_id, device.model, device.protocol_id)
        self.hass.async_create_task(
            self.hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": SOURCE_INTEGRATION_DISCOVERY},
                data={
                    CONF_KIND: KIND_DEVICE,
                    CONF_DEVICE_ID: device.device_id,
                    CONF_MODULE: device.module,
                    CONF_MODEL: device.model,
                    CONF_PROTOCOL: device.protocol_id,
                    "auto_add": auto_add,
                    "values": {value.name: value.unit for value in device.values},
                },
            ),
            eager_start=True,
        )

    @callback
    def async_forget_offer(self, device_id: str) -> None:
        """Offer the device again the next time it sends (after its entry was removed)."""
        self._offered.discard(device_id)
