"""Payloads for the firmware's LED vendor properties (see docs/protocol.md)."""

from __future__ import annotations

import enum
import struct
from dataclasses import dataclass

PROP_BASE = 0x3D00
PROP_CAPS = PROP_BASE + 0
PROP_COLOR = PROP_BASE + 1
PROP_PATTERN = PROP_BASE + 2
PROP_CLEAR = PROP_BASE + 3
PROP_RANGE = range(PROP_BASE, PROP_BASE + 0x100)

FEATURE_COLOR = 1 << 0
FEATURE_PATTERNS = 1 << 1


class Layer(enum.IntEnum):
    MANUAL = 1
    NOTIFICATION = 2


class Mode(enum.IntEnum):
    OFF = 0
    STATIC = 1
    BLINK = 2
    PULSE = 3


@dataclass(frozen=True)
class Caps:
    version: int
    features: int


@dataclass(frozen=True)
class Pattern:
    layer: Layer
    mode: Mode
    color: tuple[int, int, int]
    """RGB, 0-65535 per channel."""
    period_ms: int = 0
    duration_ms: int = 0
    brightness_min: int = 0
    brightness_max: int = 65535

    def __post_init__(self) -> None:
        if self.layer not in Layer:
            raise ValueError("layer must be MANUAL or NOTIFICATION")
        if self.mode == Mode.PULSE and self.brightness_min > self.brightness_max:
            raise ValueError("brightness_min is above brightness_max")
        if self.layer == Layer.NOTIFICATION and self.duration_ms <= 0:
            raise ValueError("a notification needs a duration")

    def encode(self) -> bytes:
        return struct.pack(
            "<BBHHHHIHH",
            self.layer,
            self.mode,
            *self.color,
            self.period_ms,
            self.duration_ms,
            self.brightness_min,
            self.brightness_max,
        )


def encode_color(rgb16: tuple[int, int, int]) -> bytes:
    return struct.pack(">HHH", *rgb16)


def encode_clear(layer: Layer) -> bytes:
    return bytes([layer])


def decode_caps(value: bytes) -> Caps:
    version, features = struct.unpack_from("<BI", value)
    return Caps(version, features)


def rgb8_to_16(rgb: tuple[int, int, int], brightness: int = 255) -> tuple[int, int, int]:
    """Scale 8-bit RGB by an HA brightness (0-255) to 16-bit channels."""
    return tuple(round(c * 257 * brightness / 255) for c in rgb)  # type: ignore[return-value]
