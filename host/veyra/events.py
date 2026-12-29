"""Live updates to connected clients. Events are hints: clients refetch state on connect."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass(eq=False)
class Subscriber:
    device_id: str
    remote: bool
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=256))


class Hub:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[Subscriber] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, device_id: str, remote: bool) -> Subscriber:
        sub = Subscriber(device_id, remote)
        self._subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subscribers.discard(sub)

    def publish(self, kind: str, **data: object) -> None:
        """Safe to call from any thread."""
        self._call(self._publish, {"type": kind, **data})

    def disconnect(self, device_id: str | None = None) -> None:
        """Close one device's connections, or all of them."""
        self._call(self._disconnect, lambda sub: device_id in (None, sub.device_id))

    def disconnect_remote(self) -> None:
        self._call(self._disconnect, lambda sub: sub.remote)

    def _call(self, fn, arg) -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(fn, arg)

    def _publish(self, event: dict) -> None:
        for sub in list(self._subscribers):
            if sub.queue.full():
                self._close(sub)  # too slow; it will reconnect and refetch
            else:
                sub.queue.put_nowait(event)

    def _disconnect(self, matches) -> None:
        for sub in list(self._subscribers):
            if matches(sub):
                self._close(sub)

    def _close(self, sub: Subscriber) -> None:
        self._subscribers.discard(sub)
        while not sub.queue.empty():
            sub.queue.get_nowait()
        sub.queue.put_nowait(None)
