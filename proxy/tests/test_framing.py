import pytest

from zbt2_thread_led import hdlc, led, spinel


def test_fcs_matches_crc16_x25_check_value():
    assert hdlc.fcs16(b"123456789") ^ 0xFFFF == 0x906E


@pytest.mark.parametrize("payload", [b"\x80\x02\x00", bytes(range(256)), b"\x7e\x7d\x11\x13\xf8"])
def test_hdlc_round_trip(payload):
    encoded = hdlc.encode(payload)
    assert encoded[0] == hdlc.FLAG and encoded[-1] == hdlc.FLAG
    assert hdlc.FLAG not in encoded[1:-1]
    assert hdlc.decode(encoded[1:-1]) == payload


def test_hdlc_rejects_bad_fcs():
    encoded = bytearray(hdlc.encode(b"\x80\x02\x00"))
    encoded[2] ^= 0x01
    assert hdlc.decode(bytes(encoded[1:-1])) is None


def test_splitter_handles_split_and_back_to_back_frames():
    a, b = hdlc.encode(b"\x81\x02\x00"), hdlc.encode(b"\x82\x02\x00")
    splitter = hdlc.FrameSplitter()
    stream = a + b
    assert splitter.feed(stream[:3]) == []
    assert splitter.in_frame
    frames = splitter.feed(stream[3:])
    assert [hdlc.decode(f) for f in frames] == [b"\x81\x02\x00", b"\x82\x02\x00"]
    assert not splitter.in_frame


def test_packed_integers():
    assert spinel.encode_packed(0) == b"\x00"
    assert spinel.encode_packed(0x3D00) == b"\x80\x7a"
    assert spinel.decode_packed(b"\x80\x7a", 0) == (0x3D00, 2)


def test_build_and_parse():
    raw = spinel.build(1, 0, spinel.CMD_PROP_VALUE_SET, led.PROP_COLOR, b"\x01\x02\x03")
    frame = spinel.parse(raw)
    assert frame == spinel.Frame(iid=1, tid=0, command=3, prop=led.PROP_COLOR, value=b"\x01\x02\x03")


def test_reset_detection():
    reset = spinel.parse(spinel.build(0, 0, spinel.CMD_PROP_VALUE_IS, spinel.PROP_LAST_STATUS, b"\x72"))
    error = spinel.parse(spinel.build(0, 0, spinel.CMD_PROP_VALUE_IS, spinel.PROP_LAST_STATUS, b"\x03"))
    assert reset.is_reset
    assert not error.is_reset


def test_pattern_encoding_matches_firmware_layout():
    pattern = led.Pattern(led.Layer.NOTIFICATION, led.Mode.BLINK, (0x0102, 0x0304, 0x0506), 500, 2000, 0, 65535)
    assert pattern.encode() == bytes.fromhex("0202020104030605f401d00700000000ffff")
    assert len(pattern.encode()) == 18


@pytest.mark.parametrize(
    "kwargs",
    [
        {"layer": led.Layer.NOTIFICATION, "duration_ms": 0},
        {"layer": led.Layer.MANUAL, "mode": led.Mode.PULSE, "brightness_min": 10, "brightness_max": 5},
    ],
)
def test_pattern_validation(kwargs):
    base = {"layer": led.Layer.MANUAL, "mode": led.Mode.BLINK, "color": (1, 2, 3), "duration_ms": 100}
    with pytest.raises(ValueError):
        led.Pattern(**(base | kwargs))


def test_rgb_scaling():
    assert led.rgb8_to_16((255, 0, 128)) == (65535, 0, 32896)
    assert led.rgb8_to_16((255, 255, 255), 0) == (0, 0, 0)
