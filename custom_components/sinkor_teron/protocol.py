"""Minimal async TCP client for the Zengge/Surplife 0x82 controller (AK001-ZJ21413, ZG-BK38)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

_LOGGER = logging.getLogger(__name__)

TIMEOUT = 4.0
STATE_WAIT = 3.0
STATE_ATTEMPTS = 3
STATE_RETRY_PAUSE = 5.0
CMD_QUERY = bytes((0x81, 0x8A, 0x8B, 0x96))
CMD_ON = bytes((0x71, 0x23, 0x0F, 0xA3))
CMD_OFF = bytes((0x71, 0x24, 0x0F, 0xA4))
POWER_ON = 0x23
POWER_OFF = 0x24
STD_LEN = 14
WRAP_HEADER = (0xB0, 0xB1, 0xB2, 0xB3)


class SinkorTeronError(Exception):
    """Communication error with the lamp."""


@dataclass(frozen=True)
class SinkorState:
    """Lamp state."""

    is_on: bool
    r: int
    g: int
    b: int
    w: int


def _checksum(data: bytes | bytearray) -> int:
    return sum(data) & 0xFF


def _with_checksum(data: bytes | bytearray) -> bytes:
    return bytes(data) + bytes((_checksum(data),))


def parse_state(data: bytes) -> SinkorState | None:
    """Find the last valid state frame in a raw TCP buffer."""
    result: SinkorState | None = None
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if b == 0x81 and i + STD_LEN <= n and data[i + 2] in (POWER_ON, POWER_OFF):
            f = data[i : i + STD_LEN]
            result = SinkorState(f[2] == POWER_ON, f[6], f[7], f[8], f[9])
            i += STD_LEN
            continue
        if b == 0xB0 and i + 11 <= n and tuple(data[i : i + 4]) == WRAP_HEADER:
            inner_len = (data[i + 8] << 8) | data[i + 9]
            total = 10 + inner_len + 1
            if i + total > n:
                break
            p = data[i + 10 : i + 10 + inner_len]
            if len(p) >= 13 and p[0] == 0xEA and p[1] == 0x81 and p[6] in (POWER_ON, POWER_OFF):
                result = SinkorState(p[6] == POWER_ON, p[9], p[10], p[11], p[12])
            i += total
            continue
        i += 1
    return result


class SinkorTeronClient:
    """Short-lived TCP connection per operation, serialised with a lock."""

    def __init__(self, host: str, port: int = 5577) -> None:
        self._host = host
        self._port = port
        self._lock = asyncio.Lock()
        self._seq = 0

    def _next_seq(self) -> int:
        seq = self._seq
        self._seq = (self._seq + 1) % 256
        return seq

    def _white_frame(self, w_pct: int) -> bytes:
        inner = bytes((0xE0, 0x01, 0x00, 0xB1, 0, 0, 0, 0, w_pct, 0, 0, 0x14, 0, 0))
        head = bytes((*WRAP_HEADER, 0x00, 0x01, 0x02, self._next_seq(), 0x00, len(inner)))
        return _with_checksum(head + inner)

    @staticmethod
    def _rgb_frame(r: int, g: int, b: int) -> bytes:
        return _with_checksum(bytes((0x31, r, g, b, 0x00, 0x00, 0xF0, 0x0F)))

    async def _drain(self, reader: asyncio.StreamReader, timeout: float, until_state: bool = False) -> bytes:
        buf = b""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            remaining = end - loop.time()
            if remaining <= 0:
                break
            try:
                chunk = await asyncio.wait_for(reader.read(512), remaining)
            except asyncio.TimeoutError:
                break
            if not chunk:
                break
            buf += chunk
            if until_state and parse_state(buf) is not None:
                break
        return buf

    async def _run(self, frames: list[bytes], query: bool, gap: float = 0.05) -> SinkorState | None:
        """Open a connection, send frames, optionally query state, close."""
        last_err: Exception | None = None
        for attempt in (1, 2):
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self._host, self._port), TIMEOUT
                )
            except (OSError, asyncio.TimeoutError) as err:
                last_err = err
                _LOGGER.debug("connect attempt %s failed: %r", attempt, err)
                await asyncio.sleep(0.3)
                continue
            try:
                for idx, frame in enumerate(frames):
                    if idx:
                        await asyncio.sleep(gap)
                    writer.write(frame)
                    await asyncio.wait_for(writer.drain(), TIMEOUT)
                if not query:
                    await asyncio.sleep(0.1)
                    return None
                await self._drain(reader, 0.05)
                writer.write(CMD_QUERY)
                await asyncio.wait_for(writer.drain(), TIMEOUT)
                data = await self._drain(reader, 1.2)
                state = parse_state(data)
                if state is None:
                    raise SinkorTeronError("No valid state response from lamp")
                return state
            except (OSError, asyncio.TimeoutError) as err:
                last_err = err
                _LOGGER.debug("io attempt %s failed: %r", attempt, err)
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except (OSError, asyncio.TimeoutError):
                    pass
        raise SinkorTeronError(f"Cannot talk to lamp {self._host}:{self._port}: {last_err!r}")

    async def _query_once(self) -> tuple[SinkorState | None, bytes]:
        """One connection: drain, send query, wait up to STATE_WAIT for a valid frame."""
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self._host, self._port), TIMEOUT
        )
        try:
            await self._drain(reader, 0.05)
            writer.write(CMD_QUERY)
            await asyncio.wait_for(writer.drain(), TIMEOUT)
            data = await self._drain(reader, STATE_WAIT, until_state=True)
            return parse_state(data), data
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, asyncio.TimeoutError):
                pass

    async def async_get_state(self) -> SinkorState:
        """Query state with up to STATE_ATTEMPTS attempts, STATE_RETRY_PAUSE s apart.

        The lock is held only during each attempt, so commands are not blocked
        during the pauses between attempts.
        """
        last_err: Exception | None = None
        invalid = False
        for attempt in range(1, STATE_ATTEMPTS + 1):
            if attempt > 1:
                await asyncio.sleep(STATE_RETRY_PAUSE)
            async with self._lock:
                try:
                    state, data = await self._query_once()
                except (OSError, asyncio.TimeoutError) as err:
                    last_err = err
                    invalid = False
                    _LOGGER.debug("state attempt %s/%s: io error %r", attempt, STATE_ATTEMPTS, err)
                    continue
            if state is not None:
                if attempt > 1:
                    _LOGGER.debug("state attempt %s/%s succeeded", attempt, STATE_ATTEMPTS)
                return state
            invalid = True
            _LOGGER.debug(
                "state attempt %s/%s: no valid state frame (%s bytes): %s",
                attempt, STATE_ATTEMPTS, len(data), data[:64].hex(" "),
            )
        if invalid:
            raise SinkorTeronError("No valid state response from lamp")
        raise SinkorTeronError(f"Cannot talk to lamp {self._host}:{self._port}: {last_err!r}")

    async def async_turn_on(self) -> None:
        async with self._lock:
            await self._run([CMD_ON], False)

    async def async_turn_off(self) -> None:
        async with self._lock:
            await self._run([CMD_OFF], False)

    async def async_set_rgbw(self, r: int, g: int, b: int, w: int) -> None:
        """Set channels: 25-byte b1 frame for white, then 9-byte frame for RGB."""
        r, g, b, w = (max(0, min(255, int(c))) for c in (r, g, b, w))
        w_pct = max(0, min(100, round(w * 100 / 255)))
        async with self._lock:
            await self._run([self._white_frame(w_pct), self._rgb_frame(r, g, b)], False, 0.05)
