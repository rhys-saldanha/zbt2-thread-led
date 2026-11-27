from zbt2_thread_led.controller import LightState
from zbt2_thread_led.mqtt import FLASH_LONG_MS, MqttBridge, MqttConfig


def _bridge():
    return MqttBridge(MqttConfig(host="broker"), controller=None)


def test_turn_on_with_colour_and_effect():
    state, flash = _bridge().parse_command(
        {"state": "ON", "color": {"r": 255, "g": 0, "b": 10}, "brightness": 128, "effect": "pulse"}, LightState()
    )
    assert flash is None
    assert state == LightState(on=True, rgb=(255, 0, 10), brightness=128, effect="pulse")


def test_turn_off_keeps_colour():
    current = LightState(on=True, rgb=(1, 2, 3))
    state, _ = _bridge().parse_command({"state": "OFF"}, current)
    assert state == LightState(on=False, rgb=(1, 2, 3))


def test_flash_is_a_notification_not_a_state_change():
    state, flash = _bridge().parse_command({"state": "ON", "flash": "long"}, LightState(rgb=(9, 9, 9)))
    assert state is None
    assert flash.duration_ms == FLASH_LONG_MS
    assert flash.rgb == (9, 9, 9)


def test_unknown_effect_is_ignored():
    state, _ = _bridge().parse_command({"state": "ON", "effect": "rainbow"}, LightState(effect="blink"))
    assert state.effect == "blink"


def test_discovery_has_no_identifying_details():
    payload = _bridge().discovery_payload()
    assert payload["unique_id"] == "zbt2_thread_led_led"
    assert payload["device"]["identifiers"] == ["zbt2_thread_led"]
