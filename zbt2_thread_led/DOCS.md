# ZBT-2 Thread LED

Runs a Spinel proxy between the ZBT-2 and the OpenThread Border Router app,
and exposes the ZBT-2's LED as an MQTT light.

Requires the custom RCP firmware from this repository's releases. With stock
firmware the light stays unavailable and Thread keeps working.

## Setup

1. Flash the custom firmware (see the repository README).
2. Set **Device** here to the ZBT-2 and start this app.
3. In the OpenThread Border Router app, set `network_device` to
   `127.0.0.1:9999` (or your **Listen port**), turn `flow_control` off, and
   restart it.

The light is published to the Mosquitto app by default. If Home Assistant's
MQTT integration uses a different broker, set `mqtt_host` (and
`mqtt_port`, `mqtt_username`, `mqtt_password`) to that broker. The app needs
`zbt2_thread_led/#` and `homeassistant/light/<node_id>/config`.

Stop this app and clear `network_device` to go back to a direct connection.
