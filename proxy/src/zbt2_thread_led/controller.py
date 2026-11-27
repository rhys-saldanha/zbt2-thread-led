"""Light state, translated into LED vendor property writes."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import pathlib
from dataclasses import dataclass

from . import led
from .proxy import SpinelError, SpinelProxy

_LOGGER = logging.getLogger(__name__)

EFFECT_SOLID = "solid"
EFFECT_BLINK = "blink"
EFFECT_PULSE = "pulse"
EFFECTS = [EFFECT_SOLID, EFFECT_BLINK, EFFECT_PULSE]

BLINK_PERIOD_MS = 1000
PULSE_PERIOD_MS = 2760
FLASH_PERIOD_MS = 500


@dataclass
class LightState:
    on: bool = False
    rgb: tuple[int, int, int] = (255, 255, 255)
    brightness: int = 76
    effect: str = EFFECT_SOLID


@dataclass(frozen=True)
class Notification:
    rgb: tuple[int, int, int]
    duration_ms: int
    effect: str = EFFECT_BLINK
    period_ms: int | None = None
    brightness: int = 255


class LedController:
    def __init__(self, proxy: SpinelProxy, state_path: pathlib.Path | None = None) -> None:
        self._proxy = proxy
        self._state_path = state_path
        self.state = self._load()
        self.supported = False
        self._lock = asyncio.Lock()

    async def probe(self) -> bool:
        """Ask the RCP for its LED capabilities. False on stock firmware."""
        try:
            frame = await self._proxy.get_prop(led.PROP_CAPS)
            caps = led.decode_caps(frame.value)
        except (SpinelError, TimeoutError, ConnectionError, ValueError) as err:
            _LOGGER.warning("RCP has no LED control (%s); is the custom firmware flashed?", err)
            self.supported = False
            return False
        self.supported = bool(caps.features & led.FEATURE_COLOR)
        _LOGGER.info("RCP LED protocol v%d, features 0x%08x", caps.version, caps.features)
        return self.supported

    async def set_state(self, state: LightState) -> None:
        async with self._lock:
            await self._apply(state)
            self.state = state
            self._save()

    async def replay(self) -> None:
        """Re-send the current state, e.g. after the RCP resets."""
        if await self.probe():
            async with self._lock:
                await self._apply(self.state)

    async def notify(self, notification: Notification) -> None:
        mode = {
            EFFECT_SOLID: led.Mode.STATIC,
            EFFECT_BLINK: led.Mode.BLINK,
            EFFECT_PULSE: led.Mode.PULSE,
        }[notification.effect]
        period = notification.period_ms
        if period is None:
            period = PULSE_PERIOD_MS if mode == led.Mode.PULSE else FLASH_PERIOD_MS
        pattern = led.Pattern(
            layer=led.Layer.NOTIFICATION,
            mode=mode,
            color=led.rgb8_to_16(notification.rgb, notification.brightness),
            period_ms=period,
            duration_ms=notification.duration_ms,
        )
        async with self._lock:
            await self._proxy.set_prop(led.PROP_PATTERN, pattern.encode())

    async def _apply(self, state: LightState) -> None:
        if not state.on:
            await self._proxy.set_prop(led.PROP_CLEAR, led.encode_clear(led.Layer.MANUAL))
            return

        color = led.rgb8_to_16(state.rgb, state.brightness)
        if state.effect == EFFECT_BLINK:
            pattern = led.Pattern(led.Layer.MANUAL, led.Mode.BLINK, color, period_ms=BLINK_PERIOD_MS)
        elif state.effect == EFFECT_PULSE:
            pattern = led.Pattern(
                led.Layer.MANUAL, led.Mode.PULSE, color, period_ms=PULSE_PERIOD_MS, brightness_min=6554
            )
        else:
            await self._proxy.set_prop(led.PROP_COLOR, led.encode_color(color))
            return
        await self._proxy.set_prop(led.PROP_PATTERN, pattern.encode())

    def _load(self) -> LightState:
        if self._state_path is None or not self._state_path.exists():
            return LightState()
        try:
            data = json.loads(self._state_path.read_text())
            data["rgb"] = tuple(data["rgb"])
            return LightState(**data)
        except (ValueError, TypeError, KeyError) as err:
            _LOGGER.warning("Ignoring unreadable state file: %s", err)
            return LightState()

    def _save(self) -> None:
        if self._state_path is None:
            return
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dataclasses.asdict(self.state)))
        tmp.replace(self._state_path)
