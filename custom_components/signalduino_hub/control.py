"""Devices that can be switched: which entities their FHEM set commands become.

``on`` + ``off`` become a switch, with ``dim`` a light. Every other command
is a button; next to a switch or light the buttons start disabled (an FS20
dimmer has 30 commands). Remotes, doorbells and switches also get an event
entity that fires when the device itself sends (a button pressed on the
remote), not when Home Assistant switched it.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from pysignalduino.devices import DeviceMessage

from . import SignalduinoConfigEntry, get_bus
from .const import CONF_DEVICE_ID, CONF_SEND_RADIO, SIGNAL_DEVICE_MESSAGE
from .entity import device_device_info

_DIM_LEVEL = re.compile(r"dim(\d+)%")
ON_STATES = frozenset({"on", "on-for-timer", "on-old-for-timer", "on-old-for-timer-prev", "on-100-for-timer-prev"})
OFF_STATES = frozenset({"off", "off-for-timer", "dim00%"})

# what a device of these modules reports when its own buttons are pressed (besides its set commands)
EVENT_MODULES: dict[str, frozenset[str]] = {
    "SD_UT": frozenset(),
    "IT": frozenset({"on", "off", "dimup", "dimdown"}),
    "FS20": frozenset(
        {"on", "off", "toggle", "dimup", "dimdown", "dimupdown", "timer", "on-for-timer", "off-for-timer"}
    ),
    "FS10": frozenset({"on", "off", "dimup", "dimdown"}),
    "SD_GT": frozenset({"on", "off"}),
    "SD_BELL": frozenset({"ring", "Alarm"}),
    "SD_RSL": frozenset({"on", "off"}),
}
EVENT_OTHER = "other"


@dataclass(frozen=True)
class Controls:
    switch: bool
    light: bool
    buttons: tuple[str, ...]

    @property
    def main(self) -> bool:
        return self.switch or self.light


def controls(commands: list[str]) -> Controls:
    has_on_off = "on" in commands and "off" in commands
    light = has_on_off and "dim" in commands
    main = {"on", "off", "dim"} if has_on_off else set()
    buttons = tuple(c for c in commands if c not in main and not (light and _DIM_LEVEL.fullmatch(c)))
    return Controls(switch=has_on_off and not light, light=light, buttons=buttons)


def dim_levels(commands: list[str]) -> list[int]:
    """The dim levels above 0 % of the commands ``dim06%`` .. ``dim100%``."""
    return sorted(int(m.group(1)) for c in commands if (m := _DIM_LEVEL.fullmatch(c)) and int(m.group(1)) > 0)


def first_word(state: Any) -> str:
    return str(state).split(" ", 1)[0] if state is not None else ""


def state_is_on(state: Any) -> bool | None:
    """on/off of a FHEM state text (``on``, ``on-for-timer 60``, ``dim50%`` ...); None if it says neither."""
    word = first_word(state)
    if word in OFF_STATES:
        return False
    if word in ON_STATES or _DIM_LEVEL.fullmatch(word) or word in ("dimup", "dimdown"):
        return True
    return None


def dim_percent(state: Any, dim: Any) -> int | None:
    """The dim level in percent: reading ``dim`` (IT, FS20 with dim) or the state ``dimNN%``."""
    for text in (dim, first_word(state)):
        if text is None:
            continue
        match = _DIM_LEVEL.fullmatch(str(text))
        try:
            return int(match.group(1)) if match else int(float(str(text)))
        except ValueError:
            continue
    return None


class DeviceControlEntity(Entity):
    """An entity that sends a set command of its device and follows its state reading."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_assumed_state = True  # the radio gets no answer from the device

    def __init__(self, entry: SignalduinoConfigEntry, key: str) -> None:
        self.entry = entry
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{self.device_id}_{key}"
        self._attr_device_info: DeviceInfo = device_device_info(entry)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_DEVICE_MESSAGE.format(self.device_id), self._on_message)
        )

    def reading(self, name: str) -> Any:
        record = get_bus(self.hass).context.get(self.device_id)
        return record.reading(name) if record is not None else None

    async def async_send(self, command: str, *args: str) -> None:
        radio = self.entry.options.get(CONF_SEND_RADIO) or None  # empty: the radio that heard it last
        await get_bus(self.hass).async_send(self.device_id, command, list(args), radio)

    @callback
    def _on_message(self, message: DeviceMessage) -> None:
        if any(value.name in ("state", "dim") for value in message.values):
            self.async_write_ha_state()


def device_commands(hass: HomeAssistant, entry: SignalduinoConfigEntry) -> list[str]:
    return get_bus(hass).commands(entry.data[CONF_DEVICE_ID])


@callback
def async_setup_controls(
    hass: HomeAssistant,
    entry: SignalduinoConfigEntry,
    make: Any,
    add_entities: Any,
) -> None:
    """Add the entities ``make(commands)`` gives, now and when new commands come (SD_GT learns its codes)."""
    created: set[str] = set()

    @callback
    def update(_message: DeviceMessage | None = None) -> None:
        new = [entity for entity in make(device_commands(hass, entry)) if entity.unique_id not in created]
        created.update(str(entity.unique_id) for entity in new)
        if new:
            add_entities(new)

    update()
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_DEVICE_MESSAGE.format(entry.data[CONF_DEVICE_ID]), update)
    )
