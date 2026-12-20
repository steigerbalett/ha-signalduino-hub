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
import contextlib
import dataclasses
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_INTEGRATION_DISCOVERY
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from pysignalduino import DecodedMessage, SendError, SignalduinoError, devices
from pysignalduino.devices import DeviceContext, DeviceError, DeviceMessage, Reading

from .const import (
    CONF_ADDRESS,
    CONF_DEFINITION,
    CONF_DEVICE_ID,
    CONF_KIND,
    CONF_MODEL,
    CONF_MODULE,
    CONF_PROTOCOL,
    CONF_SEND_RADIO,
    CROSS_RADIO_WINDOW,
    DEFAULT_LONGIDS,
    DEFAULT_MINSECS,
    DOMAIN,
    EVENT_MESSAGE,
    KIND_DEVICE,
    LONGID_MODULES,
    OFFER_LIMIT,
    OFFER_WINDOW,
    SIGNAL_DEVICE_MESSAGE,
    STORAGE_KEY,
    STORAGE_VERSION,
    TIMER_INTERVAL,
    WEAK_CHECK_THRESHOLD,
)

_LOGGER = logging.getLogger(__name__)

RECENT_MESSAGES = 50
SAVE_DELAY = 60.0
# devices without an entry (the neighbour's sensors, ids that changed with a new battery)
# are forgotten after a day without messages
FORGET_AFTER = 86400.0
PRUNE_EVERY = 3600.0
# internals that must survive a restart: KOPP_FC's block counter (the receiver ignores a repeated one)
SAVED_INTERNALS = ("blkctr",)
# module data that must survive a restart: SOMFY's stored rolling codes, Fernotron's toggle counters
SAVED_MODULE_DATA = ("SOMFY", "Fernotron")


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
        self._unsub_due: CALLBACK_TYPE | None = None  # the next module timer, on time (a shutter's stop)
        self._due: float | None = None
        self._last_prune = 0.0
        self.radios: dict[str, Any] = {}  # title -> RadioHub (no import: hub imports the bus)
        self.last_radio: dict[str, str] = {}  # device id -> title of the radio that heard it first, last time
        self._define_attributes: dict[str, dict[str, str]] = {}  # attributes FHEM's define set (model, ...)
        # FHEM's IO attributes longids and minsecs, the same for all radios (options of the radio entries)
        self.longids: str = DEFAULT_LONGIDS
        self.minsecs: float = DEFAULT_MINSECS
        self._entry_longids: dict[str, str] = {}  # device id -> longids its entry was created with
        self._last_sent: dict[str, tuple[float, tuple[tuple[str, Any], ...]]] = {}  # device id -> minsecs check
        self._replacing: dict[str, Any] = {}  # LaCrosse device id -> its record while a new battery is awaited
        self._event_modules: frozenset[str] = frozenset()  # devices that report button presses: no minsecs
        self._offer_times: deque[float] = deque()  # when new devices were offered (flood protection)
        self._flood_logged = 0.0

    async def async_load(self) -> None:
        """Read the saved readings."""
        data = await self._store.async_load() or {}
        self._saved = data.get("devices", {})
        for module, values in data.get("module_data", {}).items():
            if module in SAVED_MODULE_DATA and isinstance(values, dict):
                self.context.module_data.setdefault(module, {}).update(values)

    @callback
    def async_start(self) -> None:
        """Start the module timers (when an entry is set up; again after the last one was unloaded)."""
        if self._unsub_timer is None:
            self._unsub_timer = async_track_time_interval(self.hass, self._run_timers, TIMER_INTERVAL)

    @callback
    def async_shutdown(self) -> None:
        """Stop the module timers: Home Assistant stops, or no entry of the integration is loaded."""
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        if self._unsub_due is not None:
            self._unsub_due()
            self._unsub_due = None
            self._due = None

    @callback
    def apply_settings(self, longids: str | None, minsecs: float | None) -> None:
        """The longids and minsecs options (of the radios; None: keep)."""
        if longids is not None:
            self.longids = longids.strip()
            if self.longids:
                self.context.io_attributes["longids"] = self.longids
            else:
                self.context.io_attributes.pop("longids", None)  # each module's own default, as in FHEM
        if minsecs is not None:
            self.minsecs = max(float(minsecs), 0.0)

    def set_event_modules(self, modules: frozenset[str]) -> None:
        self._event_modules = modules

    @callback
    def register_radio(self, hub: Any) -> None:
        self.radios[hub.title] = hub

    @callback
    def unregister_radio(self, hub: Any) -> None:
        if self.radios.get(hub.title) is hub:
            del self.radios[hub.title]

    @callback
    def async_add_device(
        self,
        device_id: str,
        module: str,
        attributes: dict[str, str],
        definition: str | None = None,
        *,
        longids: str | None = None,
        address: str | None = None,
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
            saved = self._saved.get(device_id, {})
            for name, (value, when) in saved.get("readings", {}).items():
                record.readings[name] = Reading(value, when)
            for name, value in saved.get("internals", {}).items():
                if name in SAVED_INTERNALS:
                    record.internals[name] = value
        defaults = self._define_attributes.setdefault(device_id, dict(record.attributes))
        record.attributes = {**defaults, **attributes}
        self._added.add(device_id)
        if module in LONGID_MODULES:
            self._entry_longids[device_id] = longids if longids is not None else self.longids
        if address and address != device_id:
            self.context.devices[address] = record  # LaCrosse after a battery change: the new id finds the device

    @callback
    def async_import_readings(self, device_id: str, module: str, readings: dict[str, tuple[str, float]]) -> None:
        """Readings of a device taken over from FHEM's statefile (before its entry is set up).

        They carry state that must not get lost on the move: SOMFY's rolling code and key, the
        counters of SD_Keeloq, the totals of CUL_EM and Revolt.
        """
        saved = self._saved.setdefault(device_id, {"module": module, "readings": {}, "internals": {}})
        saved["module"] = module
        saved.setdefault("readings", {}).update({name: [value, when] for name, (value, when) in readings.items()})
        record = self.context.get(device_id)
        if record is not None and record.module == module and device_id not in self._added:
            for name, (value, when) in readings.items():
                record.readings[name] = Reading(value, when)
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    @callback
    def async_remove_device(self, device_id: str) -> None:
        """The device entry was deleted: forget the device, offer it again when it sends."""
        self._added.discard(device_id)
        record = self.context.get(device_id)
        for key in [key for key, other in self.context.devices.items() if other is record and key != device_id]:
            del self.context.devices[key]
        self.context.remove(device_id)
        self._entry_longids.pop(device_id, None)
        self._last_sent.pop(device_id, None)
        self._replacing.pop(device_id, None)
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
            if hub is None:  # receive only (smoke alarms): never on air
                break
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
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)
        self._schedule_due()
        return sent

    def _data_to_save(self) -> dict[str, Any]:
        for device_id in self._added:
            record = self.context.get(device_id)
            if record is not None:
                self._saved[device_id] = {
                    "module": record.module,
                    "readings": {name: [r.value, r.time] for name, r in record.readings.items() if _plain(r.value)},
                    "internals": {
                        name: record.internals[name]
                        for name in SAVED_INTERNALS
                        if name in record.internals and _plain(record.internals[name])
                    },
                }
        module_data = {
            module: {key: value for key, value in values.items() if _plain(value)}
            for module, values in self.context.module_data.items()
            if module in SAVED_MODULE_DATA
        }
        return {"devices": self._saved, "module_data": module_data}

    @callback
    def _run_timers(self, _now: Any = None) -> None:
        for device in devices.run_timers(self.context):
            self._device_message(device, auto_add=False)
        self._send_timer_writes()
        self._schedule_due()
        now = self.context.clock()
        if now - self._last_prune >= PRUNE_EVERY:
            self._last_prune = now
            self._prune(now)

    def _send_timer_writes(self) -> None:
        """Send what the module timers queued (the stop of a shutter that drives to a position)."""
        for device_id, write in devices.take_writes(self.context):
            entry = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device_id)
            wanted = (entry.options.get(CONF_SEND_RADIO) or None) if entry is not None else None
            try:
                hub = self._send_radio(device_id, wanted)
                hub.sd.write(write.fn, write.msg)
            except (HomeAssistantError, SendError, SignalduinoError) as err:
                _LOGGER.warning("%s: timer command %s not sent: %s", device_id, write.msg, err)

    @callback
    def _schedule_due(self) -> None:
        """Run the timers again when the next one is due, not only every few seconds."""
        due = self.context.next_due()
        if due is None or (self._due is not None and self._due <= due):
            return
        if self._unsub_due is not None:
            self._unsub_due()
        self._due = due

        @callback
        def _fire(_now: Any) -> None:
            self._unsub_due = None
            self._due = None
            self._run_timers()

        self._unsub_due = async_call_later(self.hass, max(due - self.context.clock(), 0.0) + 0.01, _fire)

    def _prune(self, now: float) -> None:
        for device_id, record in list(self.context.devices.items()):
            if device_id in self._added or record.device_id in self._added:
                continue  # an added device, or the old sensor id of one (LaCrosse battery change)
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
        for device in self._decode(msg):
            self.last_radio[device.device_id] = radio
            self._device_message(device, auto_add)
        self._send_timer_writes()
        self._schedule_due()
        return True

    def _decode(self, msg: DecodedMessage) -> list[DeviceMessage]:
        """devices.decode, with the longids of older device entries.

        A changed longids applies to new devices only: a sensor whose entry was created with
        another longids would get another device id. If no entry has the id of the message,
        it is decoded again with the longids of the older entries.
        """
        legacy = sorted({value for value in self._entry_longids.values() if value != self.longids})
        if not legacy:
            found = devices.decode(msg, self.context)
            self._check_replaced()
            return found
        before = set(self.context.devices)
        found = devices.decode(msg, self.context)
        if not found or any(d.device_id in self._added or d.module not in LONGID_MODULES for d in found):
            self._check_replaced()
            return found
        current = self.longids
        try:
            for value in legacy:
                self._forget_new(before)
                self.apply_settings(value, None)
                again = devices.decode(msg, self.context)
                if any(d.device_id in self._added for d in again):
                    return again
            self._forget_new(before)
        finally:
            self.apply_settings(current, None)
        return devices.decode(msg, self.context)

    def _forget_new(self, before: set[str]) -> None:
        for device_id in [d for d in self.context.devices if d not in before and d not in self._added]:
            self.context.remove(device_id)

    @callback
    def async_replace_battery(self, device_id: str, seconds: int) -> None:
        """LaCrosse replaceBatteryForSec: the next new sensor id with a new battery becomes this device."""
        from pysignalduino.devices import lacrosse

        record = self.context.get(device_id)
        if record is None:
            raise ServiceValidationError(f"{device_id} is not known")
        record.device_id = device_id  # an alias key (old address) must not be the record's name
        lacrosse.replace_battery(self.context, device_id, seconds)
        self._replacing[device_id] = record

    def _check_replaced(self) -> None:
        """LaCrosse renamed a waiting device to the new sensor id: keep the device, remember the id."""
        for device_id, record in list(self._replacing.items()):
            if record.device_id != device_id:
                address = record.device_id
                record.device_id = device_id
                for key in [key for key, other in self.context.devices.items() if other is record]:
                    del self.context.devices[key]  # the address before this battery change
                self.context.devices[device_id] = record
                self.context.devices[address] = record
                del self._replacing[device_id]
                _LOGGER.info("%s: new battery, sensor id now %s", device_id, address)
                entry = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device_id)
                if entry is not None:
                    self.hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_ADDRESS: address})
            elif not record.internals.get("replaceBattery"):
                del self._replacing[device_id]

    def _too_soon(self, device: DeviceMessage) -> bool:
        """minsecs: the same values of a device again within so many seconds are not passed on."""
        if device.module in self._event_modules:
            return False  # a button pressed twice is two presses
        record = self.context.get(device.device_id)
        limit = self.minsecs
        if record is not None and "minsecs" in record.attributes:
            with contextlib.suppress(ValueError):
                limit = float(record.attributes["minsecs"])
        now = self._clock()
        key = tuple((value.name, value.value) for value in device.values)
        last = self._last_sent.get(device.device_id)
        if last is not None and last[1] == key and now - last[0] < limit:
            return True
        self._last_sent[device.device_id] = (now, key)
        return False

    def has_device_module(self, msg: DecodedMessage) -> bool:
        return (msg.clientmodule or "") in devices.modules()

    def _device_message(self, device: DeviceMessage, auto_add: bool) -> None:
        self.last_device_message[device.device_id] = device
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device.device_id)
        if entry is not None:
            if entry.source != SOURCE_IGNORE and entry.disabled_by is None and not self._too_soon(device):
                async_dispatcher_send(self.hass, SIGNAL_DEVICE_MESSAGE.format(device.device_id), device)
                self._store.async_delay_save(self._data_to_save, SAVE_DELAY)
            return
        if device.device_id in self._offered or not device.values or not self._threshold_reached(device):
            return
        if self._flooded():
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

    def _flooded(self) -> bool:
        """More than OFFER_LIMIT new devices within a minute: noise, not devices. Offer none of them."""
        now = self._clock()
        while self._offer_times and now - self._offer_times[0] > OFFER_WINDOW:
            self._offer_times.popleft()
        if len(self._offer_times) >= OFFER_LIMIT:
            if now - self._flood_logged > OFFER_WINDOW:
                self._flood_logged = now
                _LOGGER.warning(
                    "more than %d new devices within %d s: probably noise of a radio, no more are offered for now",
                    OFFER_LIMIT,
                    int(OFFER_WINDOW),
                )
            return True
        self._offer_times.append(now)
        return False

    def _threshold_reached(self, device: DeviceMessage) -> bool:
        """FHEM's autocreateThreshold: so many messages within so many seconds."""
        count, seconds = devices.autocreate_threshold(device.module, device.device_id)
        if count <= 1 and device.module in WEAK_CHECK_THRESHOLD:
            count, seconds = WEAK_CHECK_THRESHOLD[device.module]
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
