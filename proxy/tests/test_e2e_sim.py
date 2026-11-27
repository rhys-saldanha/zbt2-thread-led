"""End to end: simulated RCP with the real LED handlers <-> proxy <-> OpenThread host.

Build the binaries with firmware/sim/build.sh first; the test is skipped otherwise.
"""

import asyncio
import pathlib
import shutil

import pytest
import serial_asyncio_fast

from zbt2_thread_led.controller import LedController, LightState, Notification
from zbt2_thread_led.proxy import SpinelProxy

SIM = pathlib.Path(__file__).parents[2] / "firmware" / ".build" / "sim"
RCP, CLI = SIM / "ot-rcp", SIM / "ot-cli"

pytestmark = pytest.mark.skipif(
    not (RCP.exists() and CLI.exists() and shutil.which("socat")),
    reason="needs firmware/sim/build.sh output and socat",
)


async def _wait_for(path: pathlib.Path) -> None:
    async with asyncio.timeout(5):
        while not path.exists():
            await asyncio.sleep(0.05)


class Cli:
    def __init__(self, proc: asyncio.subprocess.Process) -> None:
        self.proc = proc

    async def run(self, command: str, timeout: float = 5) -> list[str]:
        self.proc.stdin.write(command.encode() + b"\n")
        await self.proc.stdin.drain()
        lines = []
        async with asyncio.timeout(timeout):
            while True:
                line = (await self.proc.stdout.readline()).decode().strip().removeprefix("> ")
                if line == "Done":
                    return lines
                if line.startswith("Error"):
                    raise AssertionError(f"{command}: {line}")
                if line:
                    lines.append(line)


def _log(path: pathlib.Path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


async def test_led_control_alongside_a_live_thread_network(tmp_path):
    led_log = tmp_path / "led.log"
    rcp_tty, host_tty = tmp_path / "rcp-tty", tmp_path / "host-tty"
    procs = []
    tasks = []

    async def spawn(*args, **kwargs):
        # OpenThread's simulation keeps its settings under ./tmp
        proc = await asyncio.create_subprocess_exec(*args, cwd=tmp_path, **kwargs)
        procs.append(proc)
        return proc

    try:
        await spawn("socat", f"PTY,raw,echo=0,link={rcp_tty}", f"EXEC:{RCP} 1", env={"ZBT2_SIM_LED_LOG": str(led_log)})
        await _wait_for(rcp_tty)

        proxy = SpinelProxy()
        controller = LedController(proxy)
        proxy.on_reset = controller.replay
        reader, writer = await serial_asyncio_fast.open_serial_connection(url=str(rcp_tty), baudrate=460800)
        tasks.append(asyncio.create_task(proxy.run_rcp(reader, writer)))

        # No host yet: the proxy can drive the RCP on its own
        assert await controller.probe()
        await controller.set_state(LightState(on=True, rgb=(255, 0, 0), brightness=255))
        assert _log(led_log) == ["set layer=1 mode=1 rgb=ffff00000000 period=0 duration=0 bmin=0 bmax=0"]

        server = await asyncio.start_server(proxy.handle_host, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        tasks.append(asyncio.create_task(server.serve_forever()))
        await spawn("socat", f"TCP:127.0.0.1:{port}", f"PTY,raw,echo=0,link={host_tty}")
        await _wait_for(host_tty)

        cli = Cli(
            await spawn(
                str(CLI),
                f"spinel+hdlc+uart://{host_tty}?uart-baudrate=460800",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        )

        # The host resets the RCP on start; the proxy must restore the LED
        async with asyncio.timeout(5):
            while len(_log(led_log)) < 2:
                await asyncio.sleep(0.05)
        assert _log(led_log)[1] == _log(led_log)[0]

        for command in ("dataset init new", "dataset commit active", "ifconfig up", "thread start"):
            await cli.run(command)
        async with asyncio.timeout(20):
            while (await cli.run("state")) != ["leader"]:
                await asyncio.sleep(0.5)

        # Interleave LED writes with host traffic
        async def host_traffic():
            for _ in range(50):
                assert await cli.run("state") == ["leader"]
                await cli.run("rcp version")

        async def led_traffic():
            for i in range(50):
                await controller.set_state(LightState(on=True, rgb=(i, 0, 255), effect="pulse"))
                await controller.notify(Notification(rgb=(0, 255, 0), duration_ms=1000))
            await controller.set_state(LightState(on=False))

        await asyncio.gather(host_traffic(), led_traffic())

        lines = _log(led_log)
        assert lines[-1] == "clear layer=1"
        assert sum(line.startswith("set layer=2 mode=2") for line in lines) == 50
        assert await cli.run("state") == ["leader"]
        assert (await cli.run("rcp version"))[0].startswith("OPENTHREAD/")
    finally:
        for task in tasks:
            task.cancel()
        for proc in reversed(procs):
            if proc.returncode is None:
                proc.terminate()
                await proc.wait()
