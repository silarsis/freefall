"""Only authenticated Windows desktop tasks can opt in to ongoing planning."""
import asyncio

from test_server import client
from brain_host import as_brain_host


def test_ongoing_requires_owned_drive(monkeypatch):
    as_brain_host(monkeypatch, "windows")

    async def exercise():
        async with client("drive", platform="windows", drive_consent=True, ongoing=True) as (_, session):
            assert session.ongoing
            config = session.brain().cfg
            assert config.ongoing and not config.app_client
        async with client("drive", platform="windows", drive_consent=True) as (_, session):
            assert not session.ongoing
        async with client("dry-run", platform="windows", ongoing=True, owner_token=None) as (_, session):
            assert not session.ongoing

    asyncio.run(exercise())
