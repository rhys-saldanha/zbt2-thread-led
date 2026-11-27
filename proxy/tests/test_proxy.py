import asyncio
import socket

import pytest

from zbt2_thread_led import hdlc, led, spinel
from zbt2_thread_led.proxy import SpinelError, SpinelProxy


async def _pair():
    a, b = socket.socketpair()
    return await asyncio.open_connection(sock=a), await asyncio.open_connection(sock=b)


class FakeRcp:
    """Answers every request with the same header; vendor SETs echo the value."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.received: list[spinel.Frame] = []
        self.fail_prop: int | None = None

    def send(self, payload: bytes) -> None:
        self.writer.write(hdlc.encode(payload))

    async def run(self):
        splitter = hdlc.FrameSplitter()
        while data := await self.reader.read(4096):
            for raw in splitter.feed(data):
                frame = spinel.parse(hdlc.decode(raw))
                self.received.append(frame)
                if frame.prop == self.fail_prop:
                    self.send(spinel.build(frame.iid, frame.tid, spinel.CMD_PROP_VALUE_IS, 0, b"\x03"))
                else:
                    self.send(spinel.build(frame.iid, frame.tid, spinel.CMD_PROP_VALUE_IS, frame.prop, frame.value))


class Host:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.splitter = hdlc.FrameSplitter()

    async def recv(self, timeout=1.0) -> spinel.Frame:
        async with asyncio.timeout(timeout):
            while True:
                frames = self.splitter.feed(await self.reader.read(1))
                if frames:
                    return spinel.parse(hdlc.decode(frames[0]))


@pytest.fixture
async def setup():
    proxy = SpinelProxy()
    (rcp_side_r, rcp_side_w), (fake_r, fake_w) = await _pair()
    (host_side_r, host_side_w), (h_r, h_w) = await _pair()
    rcp = FakeRcp(fake_r, fake_w)
    tasks = [
        asyncio.create_task(rcp.run()),
        asyncio.create_task(proxy.run_rcp(rcp_side_r, rcp_side_w)),
        asyncio.create_task(proxy.handle_host(host_side_r, host_side_w)),
    ]
    await asyncio.sleep(0)
    yield proxy, rcp, Host(h_r, h_w)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def test_host_traffic_passes_through(setup):
    _, _, host = setup
    host.writer.write(hdlc.encode(spinel.build(0, 5, spinel.CMD_PROP_VALUE_GET, 2)))
    reply = await host.recv()
    assert (reply.tid, reply.prop) == (5, 2)


async def test_injected_reply_is_consumed(setup):
    proxy, rcp, host = setup
    frame = await proxy.set_prop(led.PROP_COLOR, b"\xff\x00\x00")
    assert frame.value == b"\xff\x00\x00"
    assert rcp.received[-1].tid != 0
    with pytest.raises(TimeoutError):
        await host.recv(timeout=0.2)


async def test_borrows_the_host_tid_that_finished_last(setup):
    proxy, rcp, host = setup
    for tid in (3, 4):
        host.writer.write(hdlc.encode(spinel.build(0, tid, spinel.CMD_PROP_VALUE_GET, 2)))
        await host.recv()
    await proxy.get_prop(led.PROP_CAPS)
    assert rcp.received[-1].tid == 4


async def test_never_borrows_a_tid_the_host_has_in_flight(setup):
    proxy, rcp, _ = setup
    # A host request with TID 1 that the RCP has not answered yet
    proxy._track_host_request(hdlc.encode(spinel.build(0, 1, spinel.CMD_PROP_VALUE_GET, 2))[1:-1])
    await proxy.get_prop(led.PROP_CAPS)
    assert rcp.received[-1].tid == 2


async def test_host_bytes_are_held_while_a_request_is_in_flight(setup):
    proxy, rcp, host = setup
    gate = asyncio.Event()
    original_send = rcp.send

    def slow_send(payload):
        async def later():
            await gate.wait()
            original_send(payload)

        asyncio.get_running_loop().create_task(later())

    rcp.send = slow_send
    task = asyncio.create_task(proxy.get_prop(led.PROP_CAPS))
    await asyncio.sleep(0.05)
    host.writer.write(hdlc.encode(spinel.build(0, 9, spinel.CMD_PROP_VALUE_GET, 2)))
    await asyncio.sleep(0.05)
    assert [f.tid for f in rcp.received] == [1]
    rcp.send = original_send
    gate.set()
    await task
    assert (await host.recv()).tid == 9
    assert [f.tid for f in rcp.received] == [1, 9]


async def test_injected_error_raises_and_is_hidden(setup):
    proxy, rcp, host = setup
    rcp.fail_prop = led.PROP_PATTERN
    with pytest.raises(SpinelError) as err:
        await proxy.set_prop(led.PROP_PATTERN, b"\x00")
    assert err.value.status == 3
    with pytest.raises(TimeoutError):
        await host.recv(timeout=0.2)


async def test_injection_waits_for_host_frame_boundary(setup):
    proxy, rcp, host = setup
    frame = hdlc.encode(spinel.build(0, 7, spinel.CMD_PROP_VALUE_GET, 2))
    host.writer.write(frame[:3])
    await asyncio.sleep(0.05)
    task = asyncio.create_task(proxy.get_prop(led.PROP_CAPS))
    await asyncio.sleep(0.05)
    assert not task.done()
    assert rcp.received == []
    host.writer.write(frame[3:])
    await task
    assert (await host.recv()).tid == 7
    assert rcp.received[0].tid == 7
    assert rcp.received[1].prop == led.PROP_CAPS


async def test_learns_host_iid(setup):
    proxy, rcp, host = setup
    host.writer.write(hdlc.encode(spinel.build(2, 1, spinel.CMD_PROP_VALUE_GET, 2)))
    await host.recv()
    await proxy.get_prop(led.PROP_CAPS)
    assert rcp.received[-1].iid == 2


async def test_reset_is_forwarded_and_triggers_callback(setup):
    proxy, rcp, host = setup
    fired = asyncio.Event()

    async def on_reset():
        fired.set()

    proxy.on_reset = on_reset
    rcp.send(spinel.build(0, 0, spinel.CMD_PROP_VALUE_IS, spinel.PROP_LAST_STATUS, b"\x72"))
    assert (await host.recv()).is_reset
    await asyncio.wait_for(fired.wait(), 1)


async def test_works_without_a_host():
    proxy = SpinelProxy()
    (rcp_side_r, rcp_side_w), (fake_r, fake_w) = await _pair()
    rcp = FakeRcp(fake_r, fake_w)
    tasks = [asyncio.create_task(rcp.run()), asyncio.create_task(proxy.run_rcp(rcp_side_r, rcp_side_w))]
    await asyncio.sleep(0)
    rcp.send(spinel.build(0, 0, spinel.CMD_PROP_VALUE_IS, 2, b"unsolicited"))
    frame = await proxy.get_prop(led.PROP_CAPS)
    assert frame.prop == led.PROP_CAPS
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
