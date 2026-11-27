"""The small part of Spinel the proxy needs."""

from __future__ import annotations

from dataclasses import dataclass

HEADER_FLAG = 0x80

CMD_PROP_VALUE_GET = 2
CMD_PROP_VALUE_SET = 3
CMD_PROP_VALUE_IS = 6

PROP_LAST_STATUS = 0

STATUS_OK = 0
STATUS_RESET_BEGIN = 112
STATUS_RESET_END = 128


def encode_packed(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def decode_packed(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if offset >= len(data) or shift > 28:
            raise ValueError("truncated packed integer")
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7


@dataclass(frozen=True)
class Frame:
    iid: int
    tid: int
    command: int
    prop: int | None
    value: bytes

    @property
    def is_reset(self) -> bool:
        if self.command != CMD_PROP_VALUE_IS or self.prop != PROP_LAST_STATUS:
            return False
        try:
            return STATUS_RESET_BEGIN <= self.status < STATUS_RESET_END
        except ValueError:
            return False

    @property
    def status(self) -> int:
        if self.prop != PROP_LAST_STATUS:
            raise ValueError("not a LAST_STATUS frame")
        return decode_packed(self.value, 0)[0]


def parse(payload: bytes) -> Frame | None:
    if not payload or payload[0] & 0xC0 != HEADER_FLAG:
        return None
    header = payload[0]
    try:
        command, offset = decode_packed(payload, 1)
        prop = None
        if command in (CMD_PROP_VALUE_GET, CMD_PROP_VALUE_SET, CMD_PROP_VALUE_IS):
            prop, offset = decode_packed(payload, offset)
    except ValueError:
        return None
    return Frame(
        iid=(header >> 4) & 0x3,
        tid=header & 0xF,
        command=command,
        prop=prop,
        value=payload[offset:],
    )


def build(iid: int, tid: int, command: int, prop: int, value: bytes = b"") -> bytes:
    header = HEADER_FLAG | (iid & 0x3) << 4 | (tid & 0xF)
    return bytes([header]) + encode_packed(command) + encode_packed(prop) + value
