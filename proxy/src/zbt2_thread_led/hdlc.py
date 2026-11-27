"""HDLC-lite framing as used by Spinel (OpenThread src/lib/hdlc)."""

from __future__ import annotations

FLAG = 0x7E
ESCAPE = 0x7D
_NEEDS_ESCAPE = frozenset({0x11, 0x13, ESCAPE, FLAG, 0xF8})
_GOOD_FCS = 0xF0B8


def _fcs_table() -> list[int]:
    table = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        table.append(crc)
    return table


_TABLE = _fcs_table()


def fcs16(data: bytes, fcs: int = 0xFFFF) -> int:
    for byte in data:
        fcs = (fcs >> 8) ^ _TABLE[(fcs ^ byte) & 0xFF]
    return fcs


def encode(payload: bytes) -> bytes:
    fcs = fcs16(payload) ^ 0xFFFF
    out = bytearray([FLAG])
    for byte in payload + fcs.to_bytes(2, "little"):
        if byte in _NEEDS_ESCAPE:
            out += bytes([ESCAPE, byte ^ 0x20])
        else:
            out.append(byte)
    out.append(FLAG)
    return bytes(out)


def decode(raw: bytes) -> bytes | None:
    """Decode the bytes between two flags. Returns None on a bad FCS."""
    out = bytearray()
    escaped = False
    for byte in raw:
        if escaped:
            out.append(byte ^ 0x20)
            escaped = False
        elif byte == ESCAPE:
            escaped = True
        else:
            out.append(byte)
    if escaped or len(out) < 3 or fcs16(out) != _GOOD_FCS:
        return None
    return bytes(out[:-2])


class FrameSplitter:
    """Split a byte stream into the raw (still escaped) contents between flags."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    @property
    def in_frame(self) -> bool:
        return bool(self._buffer)

    def feed(self, data: bytes) -> list[bytes]:
        frames = []
        for byte in data:
            if byte == FLAG:
                if self._buffer:
                    frames.append(bytes(self._buffer))
                    self._buffer.clear()
            else:
                self._buffer.append(byte)
        return frames
