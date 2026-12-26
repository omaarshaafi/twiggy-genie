"""Keeps the free host from putting the app to sleep.

Render stops a free service after 15 minutes without a request from outside, and the next visitor then waits about a
minute or sees an error. So the app opens its own public address every ten minutes. If it is down anyway, it can't wake
itself: .github/workflows/awake.yml does that from outside.
"""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import httpx

log = logging.getLogger("uvicorn.error")


async def _visit_forever(url: str, every_seconds: float) -> None:
    async with httpx.AsyncClient(timeout=60) as client:
        while True:
            await asyncio.sleep(every_seconds)
            try:
                (await client.get(url)).raise_for_status()
            except httpx.HTTPError as error:
                log.warning("Could not reach our own address: %r", error)


@asynccontextmanager
async def stay_awake(every_seconds: float = 600) -> AsyncIterator[None]:
    """Does nothing except on Render, which sets the address."""
    address = os.getenv("RENDER_EXTERNAL_URL")
    if not address:
        yield
        return
    task = asyncio.create_task(_visit_forever(f"{address}/api/health", every_seconds))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
