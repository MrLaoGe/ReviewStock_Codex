from __future__ import annotations

import time
from threading import Event, Lock
from typing import Callable, TypeVar


T = TypeVar("T")

_CACHE: dict[str, tuple[float, object]] = {}
_IN_FLIGHT: dict[str, Event] = {}
_LOCK = Lock()


def get_or_build(key: str, ttl_seconds: int, builder: Callable[[], T]) -> T:
    now = time.monotonic()
    with _LOCK:
        cached = _CACHE.get(key)
        if cached and cached[0] > now:
            return cached[1]  # type: ignore[return-value]
        event = _IN_FLIGHT.get(key)
        if event is None:
            event = Event()
            _IN_FLIGHT[key] = event
            owner = True
        else:
            owner = False

    if not owner:
        event.wait(timeout=60)
        with _LOCK:
            cached = _CACHE.get(key)
            if cached and cached[0] > time.monotonic():
                return cached[1]  # type: ignore[return-value]
        return builder()

    try:
        value = builder()
        with _LOCK:
            _CACHE[key] = (time.monotonic() + max(ttl_seconds, 1), value)
        return value
    finally:
        with _LOCK:
            finished = _IN_FLIGHT.pop(key, None)
            if finished is not None:
                finished.set()


def invalidate(prefix: str | None = None) -> None:
    with _LOCK:
        if prefix is None:
            _CACHE.clear()
            _IN_FLIGHT.clear()
            return
        for key in list(_CACHE):
            if key.startswith(prefix):
                _CACHE.pop(key, None)
