"""A transparent Spinel proxy that can splice its own requests into the stream.

The proxy owns the RCP's serial port and serves one host (otbr-agent, through
the OTBR add-on's ``network_device`` socat link) over TCP. Host bytes are
forwarded as they arrive.

Spinel replies are matched to requests by a 4-bit TID, and the RCP never
replies to TID 0, so an injected request must borrow a TID from 1-15. The
proxy tracks which TIDs the host has in flight and borrows a free one,
preferring the host's most recently completed TID: OpenThread's RadioSpinel
allocates TIDs round-robin, so that one is the last it will reuse. While an
injected request is outstanding (about a millisecond on a real RCP), host
bytes are held back, so the host cannot start using the borrowed TID. The
reply carrying it is consumed and never reaches the host.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from . import hdlc, spinel

_LOGGER = logging.getLogger(__name__)

_TIDS = range(1, 16)


class SpinelError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"RCP returned Spinel status {status}")
        self.status = status


class SpinelProxy:
    def __init__(self) -> None:
        self._rcp_writer: asyncio.StreamWriter | None = None
        self._host_writer: asyncio.StreamWriter | None = None
        self._host_task: asyncio.Task | None = None
        self._host_splitter = hdlc.FrameSplitter()
        self._host_idle = asyncio.Event()
        self._host_idle.set()
        self._host_outstanding: set[int] = set()
        self._host_last_done = 0
        self._held = bytearray()
        self._holding = False
        self._iid = 0
        self._lock = asyncio.Lock()
        self._pending: asyncio.Future[spinel.Frame] | None = None
        self._pending_tid: int | None = None
        self.on_reset: Callable[[], Awaitable[None]] | None = None
        self.connected = asyncio.Event()

    async def run_rcp(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Pump RCP -> host until the RCP stream closes."""
        self._rcp_writer = writer
        self.connected.set()
        splitter = hdlc.FrameSplitter()
        try:
            while data := await reader.read(4096):
                for raw in splitter.feed(data):
                    if not self._consume(raw):
                        await self._to_host(raw)
        finally:
            self.connected.clear()
            self._rcp_writer = None
            self._fail_pending(ConnectionError("RCP disconnected"))

    async def handle_host(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Serve one host connection; a new connection replaces the old one."""
        if self._host_task is not None and self._host_task is not asyncio.current_task():
            self._host_task.cancel()
        self._host_task = asyncio.current_task()
        self._host_writer = writer
        self._reset_host_tracking()
        _LOGGER.info("Host connected")
        try:
            while data := await reader.read(4096):
                for raw in self._host_splitter.feed(data):
                    self._track_host_request(raw)
                self._to_rcp(data)
                if self._host_splitter.in_frame:
                    self._host_idle.clear()
                else:
                    self._host_idle.set()
        finally:
            if self._host_writer is writer:
                self._host_writer = None
                self._reset_host_tracking()
            writer.close()
            _LOGGER.info("Host disconnected")

    async def request(self, command: int, prop: int, value: bytes = b"", timeout: float = 2.0) -> spinel.Frame:
        async with self._lock:
            self._pending = asyncio.get_running_loop().create_future()
            try:
                async with asyncio.timeout(timeout):
                    await self.connected.wait()
                    await self._host_idle.wait()
                    if self._rcp_writer is None:
                        raise ConnectionError("RCP not connected")
                    # No await between the idle check and the write
                    self._pending_tid = self._borrow_tid()
                    self._holding = True
                    self._rcp_writer.write(
                        hdlc.encode(spinel.build(self._iid, self._pending_tid, command, prop, value))
                    )
                    frame = await self._pending
            finally:
                self._pending = None
                self._pending_tid = None
                self._release_held()
        if frame.prop == spinel.PROP_LAST_STATUS:
            raise SpinelError(frame.status)
        return frame

    async def set_prop(self, prop: int, value: bytes) -> spinel.Frame:
        return await self.request(spinel.CMD_PROP_VALUE_SET, prop, value)

    async def get_prop(self, prop: int) -> spinel.Frame:
        return await self.request(spinel.CMD_PROP_VALUE_GET, prop)

    def _borrow_tid(self) -> int:
        if self._host_last_done and self._host_last_done not in self._host_outstanding:
            return self._host_last_done
        for tid in _TIDS:
            if tid not in self._host_outstanding:
                return tid
        raise ConnectionError("host has every TID in flight")

    def _consume(self, raw: bytes) -> bool:
        payload = hdlc.decode(raw)
        frame = spinel.parse(payload) if payload is not None else None
        if frame is None:
            return False

        if frame.is_reset:
            _LOGGER.info("RCP reset (status %d)", frame.status)
            self._host_outstanding.clear()
            if self.on_reset is not None:
                asyncio.get_running_loop().create_task(self.on_reset())
            return False

        if frame.tid == 0:
            return False

        if self._pending_tid == frame.tid and self._pending is not None and not self._pending.done():
            self._pending.set_result(frame)
            return True

        if frame.tid in self._host_outstanding:
            self._host_outstanding.discard(frame.tid)
            self._host_last_done = frame.tid
        return False

    def _track_host_request(self, raw: bytes) -> None:
        payload = hdlc.decode(raw)
        frame = spinel.parse(payload) if payload is not None else None
        if frame is None:
            return
        self._iid = frame.iid
        if frame.tid:
            self._host_outstanding.add(frame.tid)

    def _to_rcp(self, data: bytes) -> None:
        if self._holding:
            self._held += data
        elif self._rcp_writer is not None:
            self._rcp_writer.write(data)

    def _release_held(self) -> None:
        self._holding = False
        if self._held and self._rcp_writer is not None:
            self._rcp_writer.write(bytes(self._held))
        self._held.clear()

    async def _to_host(self, raw: bytes) -> None:
        writer = self._host_writer
        if writer is None or writer.is_closing():
            return
        writer.write(bytes([hdlc.FLAG]) + raw + bytes([hdlc.FLAG]))
        try:
            await writer.drain()
        except ConnectionError:
            pass

    def _reset_host_tracking(self) -> None:
        self._host_splitter = hdlc.FrameSplitter()
        self._host_idle.set()
        self._host_outstanding.clear()
        self._host_last_done = 0

    def _fail_pending(self, error: Exception) -> None:
        if self._pending is not None and not self._pending.done():
            self._pending.set_exception(error)
