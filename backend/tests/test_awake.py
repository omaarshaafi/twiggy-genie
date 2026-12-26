"""The app must keep visiting its own address, even after a visit fails, and stay quiet elsewhere."""

import asyncio

import httpx

from app import awake


def _visits(monkeypatch, address: str | None) -> list[str]:
    seen = []

    async def get(_, url: str) -> httpx.Response:
        seen.append(url)
        if len(seen) == 1:
            raise httpx.ConnectError("down")
        return httpx.Response(502 if len(seen) == 2 else 200, request=httpx.Request("GET", url))

    async def run() -> None:
        async with awake.stay_awake(every_seconds=0.01):
            await asyncio.sleep(0.3)

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    if address:
        monkeypatch.setenv("RENDER_EXTERNAL_URL", address)
    else:
        monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    asyncio.run(run())
    return seen


def test_it_visits_its_own_address_and_survives_failures(monkeypatch):
    seen = _visits(monkeypatch, "https://genie.test")
    assert len(seen) > 3 and set(seen) == {"https://genie.test/api/health"}


def test_it_visits_nothing_on_other_machines(monkeypatch):
    assert _visits(monkeypatch, None) == []
