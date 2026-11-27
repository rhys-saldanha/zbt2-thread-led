"""MQTT light with Home Assistant discovery (JSON schema)."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, replace

import aiomqtt

from .controller import EFFECTS, LedController, LightState, Notification

_LOGGER = logging.getLogger(__name__)

FLASH_SHORT_MS = 2000
FLASH_LONG_MS = 10000


@dataclass(frozen=True)
class MqttConfig:
    host: str
    port: int = 1883
    username: str | None = None
    password: str | None = None
    node_id: str = "zbt2_thread_led"
    discovery_prefix: str = "homeassistant"


class MqttBridge:
    def __init__(self, config: MqttConfig, controller: LedController) -> None:
        self._config = config
        self._controller = controller
        base = f"zbt2_thread_led/{config.node_id}"
        self.command_topic = f"{base}/set"
        self.notify_topic = f"{base}/notify"
        self.state_topic = f"{base}/state"
        self.availability_topic = f"{base}/availability"
        self.discovery_topic = f"{config.discovery_prefix}/light/{config.node_id}/config"
        self._client: aiomqtt.Client | None = None

    def discovery_payload(self) -> dict:
        node = self._config.node_id
        return {
            "name": None,
            "unique_id": f"{node}_led",
            "schema": "json",
            "command_topic": self.command_topic,
            "state_topic": self.state_topic,
            "availability_topic": self.availability_topic,
            "supported_color_modes": ["rgb"],
            "brightness": True,
            "effect": True,
            "effect_list": EFFECTS,
            "flash_time_short": FLASH_SHORT_MS // 1000,
            "flash_time_long": FLASH_LONG_MS // 1000,
            "device": {
                "identifiers": [node],
                "name": "ZBT-2 LED",
                "model": "Home Assistant Connect ZBT-2 (Thread)",
                "manufacturer": "zbt2-thread-led",
            },
        }

    def state_payload(self, state: LightState) -> dict:
        payload: dict = {"state": "ON" if state.on else "OFF"}
        if state.on:
            r, g, b = state.rgb
            payload |= {
                "color_mode": "rgb",
                "brightness": state.brightness,
                "color": {"r": r, "g": g, "b": b},
                "effect": state.effect,
            }
        return payload

    def parse_command(self, payload: dict, current: LightState) -> tuple[LightState | None, Notification | None]:
        """Turn an HA JSON light command into a new state and/or a flash."""
        rgb = current.rgb
        if color := payload.get("color"):
            rgb = (int(color["r"]), int(color["g"]), int(color["b"]))
        brightness = int(payload.get("brightness", current.brightness))

        if flash := payload.get("flash"):
            duration = FLASH_LONG_MS if flash == "long" else FLASH_SHORT_MS
            return None, Notification(rgb=rgb, duration_ms=duration, brightness=brightness)

        effect = payload.get("effect", current.effect)
        if effect not in EFFECTS:
            effect = current.effect
        on = payload.get("state", "ON") == "ON"
        return replace(current, on=on, rgb=rgb, brightness=brightness, effect=effect), None

    @staticmethod
    def parse_notification(payload: dict) -> Notification:
        rgb = payload.get("rgb", [255, 255, 255])
        return Notification(
            rgb=(int(rgb[0]), int(rgb[1]), int(rgb[2])),
            duration_ms=int(payload.get("duration_ms", 5000)),
            effect=payload.get("effect", "blink"),
            period_ms=payload.get("period_ms"),
            brightness=int(payload.get("brightness", 255)),
        )

    async def publish_availability(self) -> None:
        if self._client is None:
            return
        online = self._controller.supported
        await self._client.publish(self.availability_topic, "online" if online else "offline", retain=True)
        await self.publish_state()

    async def publish_state(self) -> None:
        if self._client is not None:
            await self._client.publish(
                self.state_topic, json.dumps(self.state_payload(self._controller.state)), retain=True
            )

    async def run(self) -> None:
        while True:
            try:
                await self._run_once()
            except aiomqtt.MqttError as err:
                _LOGGER.warning("MQTT connection lost (%s); retrying in 5 s", err)
                self._client = None
                await asyncio.sleep(5)

    async def _run_once(self) -> None:
        cfg = self._config
        will = aiomqtt.Will(self.availability_topic, "offline", retain=True)
        async with aiomqtt.Client(
            cfg.host, cfg.port, username=cfg.username, password=cfg.password, will=will
        ) as client:
            self._client = client
            _LOGGER.info("Connected to MQTT broker")
            await client.publish(self.discovery_topic, json.dumps(self.discovery_payload()), retain=True)
            await client.subscribe(self.command_topic)
            await client.subscribe(self.notify_topic)
            await self.publish_availability()
            async for message in client.messages:
                await self._handle(str(message.topic), message.payload)

    async def _handle(self, topic: str, raw: bytes | bytearray | str | None) -> None:
        try:
            payload = json.loads(raw or "{}")
            if topic == self.notify_topic:
                await self._controller.notify(self.parse_notification(payload))
                return
            state, flash = self.parse_command(payload, self._controller.state)
            if flash is not None:
                await self._controller.notify(flash)
            if state is not None:
                await self._controller.set_state(state)
                await self.publish_state()
        except Exception:  # one bad message must not stop the bridge
            _LOGGER.exception("Failed to handle %s", topic)
