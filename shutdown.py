"""Portable graceful shutdown helpers for the bridge's main asyncio loop."""

import asyncio
import signal
from contextlib import asynccontextmanager


@asynccontextmanager
async def shutdown_signals(stop_event: asyncio.Event):
    """Turn SIGINT/SIGTERM into a stop request, without cancelling API work.

    Enter from the main thread, after any interactive credential prompts.
    Restore previous signal handlers even when the protected block fails.
    """
    loop = asyncio.get_running_loop()
    previous = {}

    def request_shutdown(signum, frame):
        loop.call_soon_threadsafe(stop_event.set)

    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, request_shutdown)
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


async def wait_for_shutdown(stop_event: asyncio.Event, delay: float) -> bool:
    """Return True on a stop request, False when the poll delay expires."""
    if stop_event.is_set():
        return True
    if delay <= 0:
        await asyncio.sleep(0)
        return stop_event.is_set()
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=delay)
    except TimeoutError:
        return stop_event.is_set()
    return True
