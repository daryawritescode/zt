"""Request boundaries, error redaction and readiness behavior for the FastAPI service."""

import base64
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest

from zt_service.db import RESOURCES

ROOT = Path(__file__).resolve().parents[2]
KEY = {"Idempotency-Key": "00000000-0000-4000-8000-000000000001"}
VALID = {"project_id": "example", "title": "Task", "description": "Details", "loe": "S"}


def test_packaged_resources_match_sources() -> None:
    """Keep the shipped contract and each immutable migration aligned with their source files."""
    assert (
        RESOURCES.joinpath("openapi.yaml").read_bytes() == (ROOT / "api/openapi.yaml").read_bytes()
    )
    for source in (ROOT / "schema").glob("*.sql"):
        assert RESOURCES.joinpath(source.name).read_bytes() == source.read_bytes()


@pytest.mark.parametrize(
    "query",
    [
        "limit=101",
        "limit=0",
        "limit=no",
        "status=unknown",
        "q=x&q=y",
        "cursor=e30=",
        "cursor=W10=",
        "cursor=!",
        "unknown=value",
        "priority=P9",
        "loe=huge",
    ],
)
async def test_bad_queries(client: httpx.AsyncClient, query: str) -> None:
    """Reject malformed or unbounded query inputs before acquiring a database connection."""
    response = await client.get("/v1/tasks?" + query)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"


async def test_write_preconditions(client: httpx.AsyncClient) -> None:
    """Require a UUID replay key and a strong revision precondition for updates."""
    assert (
        await client.patch("/v1/tasks/TASK-01", json={"status": "Now"}, headers=KEY)
    ).status_code == 428
    assert (await client.post("/v1/tasks", json={})).status_code == 400


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {},
        {**VALID, "title": "  "},
        {**VALID, "title": "line\nline"},
        {**VALID, "description": ""},
        {**VALID, "status": "Done"},
        {**VALID, "revision": 100},
        {**VALID, "dependencies": ["TASK-01", "TASK-01"]},
        {**VALID, "sources": [{"label": "link", "href": "relative", "extra": True}]},
    ],
)
async def test_invalid_create_bodies(client: httpx.AsyncClient, body: object) -> None:
    """Enforce Pydantic types, field allowlists and content constraints."""
    response = await client.post(
        "/v1/tasks", content=json.dumps(body), headers={**KEY, "Content-Type": "application/json"}
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "body", [{}, {"title": None}, {"notes": None}, {"project_id": "different"}]
)
async def test_invalid_patch_bodies(client: httpx.AsyncClient, body: object) -> None:
    """Reject empty patches, explicit null collections and changes to immutable fields."""
    response = await client.patch(
        "/v1/tasks/TASK-01", json=body, headers={**KEY, "If-Match": '"1"'}
    )
    assert response.status_code == 422


async def test_bad_json_and_size_limit(client: httpx.AsyncClient) -> None:
    """Reject malformed JSON, wrong content types and oversized streamed request bodies."""
    headers = {**KEY, "Content-Type": "application/json"}
    assert (await client.post("/v1/tasks", content="{", headers=headers)).status_code == 400
    assert (await client.post("/v1/tasks", content="x", headers=KEY)).status_code == 400

    async def chunks() -> AsyncIterator[bytes]:
        """Yield a chunked body exceeding the limit without a Content-Length header."""
        yield b"x" * (1024 * 1024)
        yield b"x"

    assert (await client.post("/v1/tasks", content=chunks(), headers=headers)).status_code == 413


@pytest.mark.parametrize(
    "revision", ['W/"1"', '"0"', '"-1"', '"9223372036854775808"', '"' + "1" * 5000 + '"']
)
async def test_invalid_revisions(client: httpx.AsyncClient, revision: str) -> None:
    """Bound revision integers before they reach PostgreSQL."""
    response = await client.patch(
        "/v1/tasks/TASK-01", json={"status": "Now"}, headers={**KEY, "If-Match": revision}
    )
    assert response.status_code == 400


async def test_invalid_history_cursor(client: httpx.AsyncClient) -> None:
    """Reject a history revision larger than the PostgreSQL bigint range."""
    cursor = base64.urlsafe_b64encode(
        json.dumps({"filters": {}, "path": "/v1/tasks/TASK-01/history", "after": 2**64}).encode()
    ).decode()
    assert (await client.get("/v1/tasks/TASK-01/history?cursor=" + cursor)).status_code == 400


@pytest.mark.parametrize("error", [None, asyncpg.UndefinedTableError()])
async def test_readiness_requires_migration_record(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    error: asyncpg.UndefinedTableError | None,
) -> None:
    """Return unavailable for both an absent migrations table and an absent version row."""
    db = AsyncMock()
    db.fetchrow.return_value = None
    db.fetchrow.side_effect = error

    @asynccontextmanager
    async def database(*args: object, **kwargs: object) -> AsyncIterator[object]:
        """Supply a connection whose migration lookup is unavailable."""
        yield db

    monkeypatch.setattr("zt_service.app.database", database)
    response = await client.get("/healthz")
    assert response.status_code == 503


async def test_redacted_database_failure(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep database credentials out of public error responses."""

    @asynccontextmanager
    async def database(*args: object, **kwargs: object) -> AsyncIterator[object]:
        """Simulate a failed connection containing sensitive diagnostic text."""
        raise asyncpg.PostgresConnectionError("password=SECRET")
        yield

    monkeypatch.setattr("zt_service.app.database", database)
    response = await client.get("/healthz")
    assert response.status_code == 503
    assert "SECRET" not in response.text


async def test_contract_endpoint(client: httpx.AsyncClient) -> None:
    """Expose the canonical OpenAPI version through the FastAPI application."""
    response = await client.get("/v1/openapi.json")
    assert response.status_code == 200
    assert response.json()["openapi"] == "3.1.0"


@pytest.mark.parametrize(
    ("content", "statuses"),
    [(b'"\xff"', {400}), (b"[" * 2000 + b"0" + b"]" * 2000, {400, 422})],
)
async def test_invalid_encoding_and_excessive_json_depth(
    client: httpx.AsyncClient, content: bytes, statuses: set[int]
) -> None:
    """Return a client error for hostile JSON rather than an unhandled server exception."""
    response = await client.post(
        "/v1/tasks", content=content, headers={**KEY, "Content-Type": "application/json"}
    )
    # Python versions differ in JSON decoder recursion limits. If decoding
    # succeeds, strict model validation still rejects the non-object payload.
    assert response.status_code in statuses
    assert response.json()["error"]["code"] in {"invalid_request", "validation_error"}
