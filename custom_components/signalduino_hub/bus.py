"""Messages of all radios: duplicate filter across radios and device management.

Each radio filters repeats of its own messages (FHEM's SD_Message::Dispatch in
pysignalduino). A device in range of two or more radios is still heard by each
of them; the bus lets only the first copy through and notes which radios heard
it. Then the client module decoders of pysignalduino turn the dmsg into
devices, and the bus sends their values to the device entries, offers new
devices or adds them by itself.

The bus keeps one ``DeviceContext`` (FHEM's device hashes) for all radios. The
readings of the added devices are saved like FHEM's statefile, so modules that
build on earlier values (CUL_EM counters, Revolt energy, CUL_TX temperature and
humidity) go on after a restart. A new device is offered once it reached the
module's autocreateThreshold (for example 2 messages within 180 s).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import dataclasses
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_INTEGRATION_DISCOVERY
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from pysignalduino import DecodedMessage, SendError, SignalduinoError, devices
from pysignalduino.devices import DeviceContext, DeviceError, DeviceMessage, Reading

from .const import (
    CONF_DEFINITION,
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
    STORAGE_KEY,
    STORAGE_VERSION,
    TIMER_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

RECENT_MESSAGES = 50
SAVE_DELAY = 60.0
# devices without an entry (the neighbour's sensors, ids that changed with a new battery)
# are forgotten after a day without messages
FORGET_AFTER = 86400.0
PRUNE_EVERY = 3600.0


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
        self.context = DeviceContext()
        self._seen: dict[str, deque[float]] = {}  # device id -> times of its messages (autocreateThreshold)
        self._added: set[str] = set()  # devices with an entry: their readings are saved
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._saved: dict[str, Any] = {}
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._last_prune = 0.0
        self.radios: dict[str, Any] = {}  # title -> RadioHub (no import: hub imports the bus)
        self.last_radio: dict[str, str] = {}  # device id -> title of the radio that heard it first, last time
        self._define_attributes: dict[str, dict[str, str]] = {}  # attributes FHEM's define set (model, ...)

    async def async_load(self) -> None:
        """Read the saved readings and start the module timers."""
        self._saved = (await self._store.async_load() or {}).get("devices", {})
        if self._unsub_timer is None:
            self._unsub_timer = async_track_time_interval(self.hass, self._run_timers, TIMER_INTERVAL)

    @callback
    def async_shutdown(self) -> None:
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None

    @callback
    def register_radio(self, hub: Any) -> None:
        self.radios[hub.title] = hub

    @callback
    def unregister_radio(self, hub: Any) -> None:
        if self.radios.get(hub.title) is hub:
            del self.radios[hub.title]

    @callback
    def async_add_device(
        self, device_id: str, module: str, attributes: dict[str, str], definition: str | None = None
    ) -> None:
        """A device entry is set up: FHEM's define with the entry's attributes and the saved readings."""
        record = self.context.get(device_id)
        if record is None or record.module != module:
            record = None
            if definition:
                try:
                    record = devices.define(self.context, module, definition)
                except DeviceError as err:
                    _LOGGER.warning("%s: define %s %s failed: %s", device_id, module, definition, err)
            if record is None or record.device_id != device_id:
                record = self.context.define(device_id, module)
            for name, (value, when) in self._saved.get(device_id, {}).get("readings", {}).items():
                record.readings[name] = Reading(value, when)
        defaults = self._define_attributes.setdefault(device_id, dict(record.attributes))
        record.attributes = {**defaults, **attributes}
        self._added.add(device_id)

    @callback
    def async_remove_device(self, device_id: str) -> None:
        """The device entry was deleted: forget the device, offer it again when it sends."""
        self._added.discard(device_id)
        self.context.remove(device_id)
        self._saved.pop(device_id, None)
        self._seen.pop(device_id, None)
        self._offered.discard(device_id)
        self.last_device_message.pop(device_id, None)
        self.last_radio.pop(device_id, None)
        self._define_attributes.pop(device_id, None)
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    def commands(self, device_id: str) -> list[str]:
        """FHEM's ``set <device> ?``: the commands of the device (empty for sensors)."""
        return devices.set_commands(self.context, device_id)

    def _send_radio(self, device_id: str, wanted: str | None) -> Any:
        """The radio that sends: the chosen one, else the one that heard the device last, else any."""
        available = {title: hub for title, hub in self.radios.items() if hub.available}
        for title in (wanted, self.last_radio.get(device_id)):
            if title and title in available:
                return available[title]
        if wanted:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="radio_not_connected",
                translation_placeholders={"radio": wanted},
            )
        if not available:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_radio")
        return next(iter(available.values()))

    async def async_send(
        self, device_id: str, command: str, args: list[str] | None = None, radio: str | None = None
    ) -> list[str]:
        """FHEM's ``set <device> <command> <args>``: send it and update the device. Returns the firmware commands."""
        record = self.context.get(device_id)
        if record is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_device",
                translation_placeholders={"device": device_id},
            )
        hub = self._send_radio(device_id, radio) if devices.can_send(record.module) else None
        try:
            result = devices.set_device(self.context, device_id, command, *(args or []))
        except DeviceError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="set_failed", translation_placeholders={"error": str(err)}
            ) from err
        sent: list[str] = []
        for write in result.writes:
            assert hub is not None
            try:
                answer = hub.sd.write(write.fn, write.msg)
            except (SendError, SignalduinoError) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="command_failed",
                    translation_placeholders={"error": str(err)},
                ) from err
            sent.append(answer or write.msg)
            _LOGGER.debug("%s: set %s %s -> %s", hub.title, device_id, command, answer)
        for message in (result.message, *result.others):
            self._device_message(message, auto_add=False)
        return sent

    def _data_to_save(self) -> dict[str, Any]:
        for device_id in self._added:
            record = self.context.get(device_id)
            if record is not None:
                self._saved[device_id] = {
                    "module": record.module,
                    "readings": {name: [r.value, r.time] for name, r in record.readings.items() if _plain(r.value)},
                }
        return {"devices": self._saved}

    @callback
    def _run_timers(self, _now: Any = None) -> None:
        for device in devices.run_timers(self.context):
            self._device_message(device, auto_add=False)
        now = self.context.clock()
        if now - self._last_prune >= PRUNE_EVERY:
            self._last_prune = now
            self._prune(now)

    def _prune(self, now: float) -> None:
        for device_id, record in list(self.context.devices.items()):
            if device_id in self._added:
                continue
            last = max((reading.time for reading in record.readings.values()), default=0.0)
            if now - last > FORGET_AFTER:
                self.context.remove(device_id)
                self._seen.pop(device_id, None)
                self.last_device_message.pop(device_id, None)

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
        for device in devices.decode(msg, self.context):
            self.last_radio[device.device_id] = radio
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
                self._store.async_delay_save(self._data_to_save, SAVE_DELAY)
            return
        if device.device_id in self._offered or not device.values or not self._threshold_reached(device):
            return
        self._offered.add(device.device_id)
        self._seen.pop(device.device_id, None)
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
                    "values": self._value_names(device),
                    CONF_DEFINITION: self._definition(device.device_id),
                },
            ),
            eager_start=True,
        )

    def _definition(self, device_id: str) -> str | None:
        record = self.context.get(device_id)
        definition = record.internals.get("DEF") if record is not None else None
        return str(definition) if definition else None

    def _value_names(self, device: DeviceMessage) -> dict[str, str | None]:
        """All readings the device has so far (the offering message may carry only the changed ones)."""
        names: dict[str, str | None] = {}
        record = self.context.get(device.device_id)
        if record is not None:
            names = {name: None for name in record.readings if not name.startswith(".")}
        names.update({value.name: value.unit for value in device.values if not value.name.startswith(".")})
        return names

    def _threshold_reached(self, device: DeviceMessage) -> bool:
        """FHEM's autocreateThreshold: so many messages within so many seconds."""
        count, seconds = devices.autocreate_threshold(device.module, device.device_id)
        now = self._clock()
        seen = self._seen.setdefault(device.device_id, deque(maxlen=max(count, 1)))
        seen.append(now)
        if count <= 1:
            return True
        return len(seen) >= count and now - seen[0] <= seconds

    def snapshot(self, device_id: str) -> DeviceMessage | None:
        """The last message of the device with all its current readings, for entities that are set up now."""
        last = self.last_device_message.get(device_id)
        record = self.context.get(device_id)
        if last is None or record is None:
            return last
        units = {value.name: value.unit for value in last.values}
        values = tuple(
            devices.Value(name, reading.value, units.get(name))
            for name, reading in record.readings.items()
            if not name.startswith(".")
        )
        return dataclasses.replace(last, values=values)

    def device_values(self, device_id: str) -> dict[str, Any]:
        """The current readings of a device (diagnostics)."""
        record = self.context.get(device_id)
        if record is None:
            return {}
        return {"attributes": dict(record.attributes), "readings": {n: r.value for n, r in record.readings.items()}}


def _plain(value: Any) -> bool:
    """A reading the store can keep (JSON)."""
    return value is None or isinstance(value, str | int | float | bool)
