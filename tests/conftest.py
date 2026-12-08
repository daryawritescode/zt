"""Shared HTTP clients for validation tests and real PostgreSQL integration tests."""

import os
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio

from zt_service.app import app, lifespan


@pytest_asyncio.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    """Provide an ASGI client without starting a database pool for validation-only tests."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as value:
        yield value


@pytest_asyncio.fixture
async def database_client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    """Run the real FastAPI lifespan and asyncpg pool against the disposable PostgreSQL instance."""
    url = os.environ.get("ZT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires make test-deployment")
    monkeypatch.setenv("DATABASE_URL", url)
    async with (
        lifespan(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client
