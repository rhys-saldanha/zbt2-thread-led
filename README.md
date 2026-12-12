# zbt2-thread-led

Control the RGB LED on a **Home Assistant Connect ZBT-2** while it runs
**Thread**, as an MQTT light in Home Assistant.

> [!WARNING]
> Experimental and unofficial. It needs custom RCP firmware on the ZBT-2. It
> is tested end to end against a simulated RCP and a real OpenThread host, but
> not yet on hardware. Going back to stock is a normal firmware update.

## Why

The ZBT-2's LED is wired to its EFR32MG24 radio. The Zigbee firmware lets the
host set it (XNCP command `0x0F00`, used by bellows and the draft ZHA light
entity), but the OpenThread RCP firmware has no command for it, and
`otbr-agent` owns the serial port. See home-assistant/core#157195.

## How

```
HA light (MQTT) ──> proxy add-on ──serial──> ZBT-2 (custom RCP firmware)
                        ▲
otbr-agent ──TCP────────┘   (OTBR add-on "network_device" option)
```

- **Firmware** (`firmware/`): an SDK extension for the stock NabuCasa ZBT-2
  RCP build. It turns on OpenThread's NCP vendor hook and adds Spinel vendor
  properties that drive the existing LED manager. See
  [docs/protocol.md](docs/protocol.md). Nothing changes unless a host sends
  one of the new properties.
- **Proxy** (`proxy/`): owns the serial port and serves `otbr-agent` over
  TCP, forwarding its traffic unchanged. It splices its own LED requests in
  between host frames and hides the replies. It exposes the LED to Home
  Assistant as an MQTT light with discovery.
- **Add-on** (`zbt2_thread_led/`): runs the proxy on Home Assistant OS.

No change to `otbr-agent` or the OTBR add-on is needed.

## Install

1. **Flash the firmware.** Download the `.gbl` from the
   [releases](../../releases) (or build it, below). With the OpenThread Border
   Router add-on stopped, flash it with
   [universal-silabs-flasher](https://github.com/NabuCasa/universal-silabs-flasher):

   ```sh
   universal-silabs-flasher --device /dev/serial/by-id/<your ZBT-2> flash --firmware zbt2_openthread_rcp_led_*.gbl
   ```

2. **Install the add-on.** Add this repository to the add-on store, install
   **ZBT-2 Thread LED**, set *Device* to the ZBT-2, and start it. It uses the
   Mosquitto add-on by default; if Home Assistant's MQTT integration points at
   another broker, set `mqtt_host` and the login options to that broker.
3. **Point OTBR at the proxy.** In the OpenThread Border Router add-on's
   configuration, set `network_device` to `127.0.0.1:9999` and turn
   `flow_control` off (the proxy does hardware flow control on the real port).
   Leave `device` set to the ZBT-2: the add-on requires it, and Home Assistant
   uses it to link the adapter, but it is no longer opened. Restart the add-on.

A light called *ZBT-2 LED* appears, with colour, brightness and the effects
`solid`, `blink` and `pulse`. `light.turn_on` with `flash: short|long` blinks
on the notification layer and then falls back to the light's own state.

For other notifications, publish to `zbt2_thread_led/<node_id>/notify`:

```json
{"rgb": [0, 255, 0], "effect": "blink", "duration_ms": 10000}
```

## Caveats

- Installing a ZBT-2 firmware update offered by Home Assistant replaces this
  firmware with stock. Thread keeps working; the light goes unavailable.
- Anything else that opens the ZBT-2's serial port directly (firmware
  probing, flashing) needs the proxy add-on stopped first.
- Each LED change holds back `otbr-agent`'s traffic for one Spinel round trip
  (about a millisecond).

## Going back to stock

Stop the add-on, clear `network_device` in the OTBR add-on and select the
ZBT-2 again, then reinstall the stock Thread firmware from the ZBT-2's device
page (or with universal-silabs-flasher).

## Updating the ZBT-2 firmware

A firmware update from Home Assistant replaces this firmware with the stock
build. The update entity (`update.home_assistant_connect_zbt_2_*_firmware`) is
left enabled, so updates are offered as normal. The proxy holds the ZBT-2's
serial port, which an update also needs, so stop it first.

1. Stop the **ZBT-2 Thread LED** add-on, then the **OpenThread Border Router**
   add-on.
2. Install the update from the ZBT-2's device page. The LED light goes
   unavailable.
3. To get the LED back, flash the custom build that matches the new stock
   version:
   - The shipped `.gbl` in `firmware/artifacts/` is built on one stock version
     (the file name has it, for example `3.1.1.0`). If the update is a newer
     version, rebuild on the new base first: bump `BUILDER_COMMIT` and
     `BUILDER_IMAGE` in `firmware/builder.env` to the revision Nabu Casa used
     for that release, run `firmware/build.sh`, and check the tests below.
   - Flash it with the OTBR add-on still stopped:
     `universal-silabs-flasher --device /dev/serial/by-id/<your ZBT-2> flash --firmware <file>.gbl`
4. Start **OpenThread Border Router**, then **ZBT-2 Thread LED**. Check the log
   for `RCP LED protocol v1`, then turn the light on.

To stay on stock, skip step 3 and stop the add-on from starting (see
"Going back to stock"). Thread works either way.

## Build and test

```sh
firmware/build.sh            # firmware/artifacts/*.gbl, needs docker or podman
firmware/sim/build.sh        # simulated RCP + OpenThread host for the e2e test
cd proxy && uv run pytest    # unit tests, plus the e2e test when built
```

The end-to-end test runs OpenThread's simulated RCP with the real LED handlers
compiled in (the LED driver is stubbed), the proxy, and OpenThread's POSIX host
(`ot-cli`, which uses the same RadioSpinel code as `otbr-agent`). It forms a
Thread network, interleaves LED writes with host traffic, and checks that the
LED state comes back after the host resets the RCP.

The proxy can also drive an RCP directly, without a host, for bench tests:

```sh
uv run zbt2-thread-led --device /dev/ttyACM0 probe
uv run zbt2-thread-led --device /dev/ttyACM0 notify --rgb 0,0,255 --duration-ms 3000
```

## Licence

Apache-2.0, as for NabuCasa/silabs-firmware-builder.
