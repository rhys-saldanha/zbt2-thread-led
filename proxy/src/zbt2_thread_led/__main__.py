"""Command-line entry point: run the proxy, or talk to an RCP directly."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import pathlib

import serial_asyncio_fast

from . import led
from .controller import EFFECTS, LedController, LightState, Notification
from .proxy import SpinelProxy

_LOGGER = logging.getLogger("zbt2_thread_led")


async def _serial_loop(proxy: SpinelProxy, args: argparse.Namespace, on_connect) -> None:
    while True:
        try:
            reader, writer = await serial_asyncio_fast.open_serial_connection(
                url=args.device, baudrate=args.baudrate, rtscts=args.flow_control
            )
        except OSError as err:
            _LOGGER.warning("Cannot open %s (%s); retrying in 2 s", args.device, err)
            await asyncio.sleep(2)
            continue
        _LOGGER.info("Opened %s at %d baud", args.device, args.baudrate)
        asyncio.get_running_loop().create_task(on_connect())
        try:
            await proxy.run_rcp(reader, writer)
        except OSError as err:
            _LOGGER.warning("Serial error: %s", err)
        finally:
            writer.close()
        _LOGGER.warning("Serial port closed; reopening in 2 s")
        await asyncio.sleep(2)


async def serve(args: argparse.Namespace) -> None:
    proxy = SpinelProxy()
    controller = LedController(proxy, pathlib.Path(args.state_file) if args.state_file else None)
    bridge = None

    async def refresh() -> None:
        await controller.replay()
        if bridge is not None:
            await bridge.publish_availability()

    proxy.on_reset = refresh

    host, _, port = args.listen.rpartition(":")
    server = await asyncio.start_server(proxy.handle_host, host or "127.0.0.1", int(port))
    _LOGGER.info("Serving Spinel on %s", args.listen)

    tasks = [asyncio.create_task(_serial_loop(proxy, args, refresh)), asyncio.create_task(server.serve_forever())]
    if args.mqtt_host:
        from .mqtt import MqttBridge, MqttConfig

        bridge = MqttBridge(
            MqttConfig(
                host=args.mqtt_host,
                port=args.mqtt_port,
                username=args.mqtt_username,
                password=os.environ.get("MQTT_PASSWORD"),
                node_id=args.node_id,
            ),
            controller,
        )
        tasks.append(asyncio.create_task(bridge.run()))
    await asyncio.gather(*tasks)


async def direct(args: argparse.Namespace) -> None:
    """Drive an RCP with no host attached. Stop the OTBR add-on first."""
    proxy = SpinelProxy()
    controller = LedController(proxy)
    reader, writer = await serial_asyncio_fast.open_serial_connection(
        url=args.device, baudrate=args.baudrate, rtscts=args.flow_control
    )
    pump = asyncio.create_task(proxy.run_rcp(reader, writer))
    try:
        await proxy.connected.wait()
        if not await controller.probe():
            raise SystemExit(1)
        rgb = tuple(int(c) for c in args.rgb.split(","))
        if args.command == "set":
            await controller.set_state(LightState(on=True, rgb=rgb, brightness=args.brightness, effect=args.effect))
        elif args.command == "off":
            await controller.set_state(LightState(on=False))
        elif args.command == "notify":
            await controller.notify(
                Notification(rgb=rgb, duration_ms=args.duration_ms, effect=args.effect, brightness=args.brightness)
            )
        elif args.command == "probe":
            frame = await proxy.get_prop(led.PROP_COLOR)
            print(f"LED control supported; last colour {frame.value.hex()}")
    finally:
        pump.cancel()
        writer.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="zbt2-thread-led")
    parser.add_argument("--device", required=True, help="RCP serial port")
    parser.add_argument("--baudrate", type=int, default=460800)
    parser.add_argument("--no-flow-control", dest="flow_control", action="store_false")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="proxy Spinel over TCP and expose an MQTT light")
    p.add_argument("--listen", default="127.0.0.1:9999", help="host:port for otbr-agent")
    p.add_argument("--state-file")
    p.add_argument("--mqtt-host")
    p.add_argument("--mqtt-port", type=int, default=1883)
    p.add_argument("--mqtt-username")
    p.add_argument("--node-id", default="zbt2_thread_led")

    for name in ("probe", "set", "off", "notify"):
        p = sub.add_parser(name, help=f"{name} (direct to the RCP, no host attached)")
        p.add_argument("--rgb", default="255,255,255")
        p.add_argument("--brightness", type=int, default=255)
        p.add_argument("--effect", choices=EFFECTS, default="solid" if name == "set" else "blink")
        p.add_argument("--duration-ms", type=int, default=5000)

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(serve(args) if args.command == "serve" else direct(args))


if __name__ == "__main__":
    main()
