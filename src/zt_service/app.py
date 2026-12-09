"""FastAPI routes with asynchronous PostgreSQL transactions and bounded request parsing."""

import base64
import json
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, NoReturn
from uuid import UUID

import asyncpg
import yaml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import ValidationError

from .db import RESOURCES, configure_connection, connection_options
from .models import CreateTask, PatchTask

SPEC: dict[str, Any] = yaml.safe_load(RESOURCES.joinpath("openapi.yaml").read_text())
MAX_BODY = 1024 * 1024
MAX_REVISION = 9223372036854775807


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Create the process-local connection pool and release it at shutdown."""
    logger.remove()
    logger.add(
        sys.stderr,
        format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
        backtrace=False,
        diagnose=False,
    )
    application.state.pool = await asyncpg.create_pool(
        min_size=0, max_size=10, init=configure_connection, **connection_options()
    )
    logger.info("Task service started")
    try:
        yield
    finally:
        await application.state.pool.close()
        logger.info("Task service stopped")


app = FastAPI(title="zt", lifespan=lifespan, openapi_url=None, docs_url=None, redoc_url=None)


class Problem(Exception):
    """A public API error whose message is safe to return to callers."""

    def __init__(self, status: int, code: str, message: str, **details: Any) -> None:
        """Record the HTTP status and structured error without internal exception details."""
        self.status = status
        self.body = {"error": {"code": code, "message": message, **details}}


@app.exception_handler(Problem)
async def problem(request: Request, error: Problem) -> JSONResponse:
    """Serialize a deliberate contract error as JSON."""
    return JSONResponse(error.body, status_code=error.status)


@app.exception_handler(asyncpg.PostgresConnectionError)
@app.exception_handler(OSError)
@app.exception_handler(TimeoutError)
async def unavailable(request: Request, error: Exception) -> JSONResponse:
    """Redact connection details and expose a retryable unavailable response."""
    logger.warning("Database unavailable ({})", type(error).__name__)
    return JSONResponse(
        {"error": {"code": "service_unavailable", "message": "Database unavailable"}},
        status_code=503,
    )


@app.exception_handler(asyncpg.IntegrityConstraintViolationError)
@app.exception_handler(asyncpg.DataError)
async def integrity(request: Request, error: Exception) -> JSONResponse:
    """Map constraint failures to a validation error without exposing database internals."""
    return JSONResponse(
        {"error": {"code": "validation_error", "message": "Invalid resource or dependency"}},
        status_code=422,
    )


def invalid(message: str) -> NoReturn:
    """Reject malformed request syntax using the contract's stable error code."""
    raise Problem(400, "invalid_request", message)


@asynccontextmanager
async def database(
    request: Request, *, readonly: bool = False
) -> AsyncIterator[asyncpg.Connection]:
    """Acquire a pooled connection and commit or roll back the complete operation."""
    async with request.app.state.pool.acquire() as db:
        isolation = "repeatable_read" if readonly else "read_committed"
        async with db.transaction(isolation=isolation, readonly=readonly):
            yield db


async def task(db: asyncpg.Connection, identifier: str) -> dict[str, Any]:
    """Read a task and its ordered sources and dependencies within the current snapshot."""
    row = await db.fetchrow("SELECT * FROM tasks WHERE id = $1", identifier)
    if row is None:
        raise Problem(404, "not_found", "Task not found")
    value = dict(row)
    value["sources"] = [
        dict(r)
        for r in await db.fetch(
            "SELECT label, href FROM task_sources WHERE task_id = $1 ORDER BY position", identifier
        )
    ]
    value["dependencies"] = [
        r["depends_on"]
        for r in await db.fetch(
            "SELECT depends_on FROM task_dependencies WHERE task_id = $1 ORDER BY depends_on",
            identifier,
        )
    ]
    return value


def pagination(request: Request, allowed: set[str]) -> tuple[dict[str, str], int, Any]:
    """Validate bounded filters and require a cursor to retain its original route and filters."""
    params = dict(request.query_params)
    if params.keys() - allowed - {"limit", "cursor"} or len(
        request.query_params.multi_items()
    ) != len(params):
        invalid("Unknown or repeated filter")
    try:
        limit = int(params.pop("limit", "50"))
        if not 1 <= limit <= 100:
            raise ValueError()
        encoded = params.pop("cursor", None)
        cursor = json.loads(base64.urlsafe_b64decode(encoded).decode()) if encoded else None
        if encoded and (
            not isinstance(cursor, dict) or set(cursor) != {"filters", "path", "after"}
        ):
            raise ValueError()
        if cursor and (cursor["filters"] != params or cursor["path"] != request.url.path):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        invalid("Invalid limit or cursor")
    if (
        cursor
        and not request.url.path.endswith("/history")
        and not isinstance(cursor["after"], str)
    ):
        invalid("Invalid cursor")
    return params, limit, cursor["after"] if cursor else None


def page(
    request: Request, items: list[dict[str, Any]], limit: int, filters: dict[str, str], key: str
) -> dict[str, Any]:
    """Return one bounded page and an opaque continuation token when another item exists."""
    more = len(items) > limit
    items = items[:limit]
    cursor = None
    if more:
        data = {"filters": filters, "path": request.url.path, "after": items[-1][key]}
        cursor = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
    return {"items": items, "next_cursor": cursor}


@app.get("/healthz")
async def health(request: Request) -> dict[str, str]:
    """Report readiness only when PostgreSQL and the initial migration record are available."""
    async with database(request, readonly=True) as db:
        try:
            row = await db.fetchrow("SELECT version FROM schema_migrations WHERE version = '001'")
        except asyncpg.UndefinedTableError:
            raise Problem(503, "service_unavailable", "Database migrations pending") from None
        if row is None:
            raise Problem(503, "service_unavailable", "Database migrations pending")
    return {"status": "ok"}


@app.get("/v1/openapi.json")
async def openapi() -> dict[str, Any]:
    """Serve the version-controlled contract used by the CLI fixture suite."""
    return SPEC


@app.get("/v1/projects")
async def projects(request: Request) -> dict[str, Any]:
    """List projects by immutable ID with optional category filtering."""
    filters, limit, after = pagination(request, {"category"})
    if "category" in filters and filters["category"] not in ("General", "Products", "Labs"):
        invalid("Invalid category")
    async with database(request, readonly=True) as db:
        rows = await db.fetch(
            "SELECT * FROM projects WHERE ($1::text IS NULL OR category = $1) "
            "AND ($2::text IS NULL OR id > $2) ORDER BY id LIMIT $3",
            filters.get("category"),
            after,
            limit + 1,
        )
    return page(request, [dict(r) for r in rows], limit, filters, "id")


@app.get("/v1/projects/{identifier}")
async def project(request: Request, identifier: str) -> dict[str, Any]:
    """Fetch one project or return the contract's not-found response."""
    async with database(request, readonly=True) as db:
        row = await db.fetchrow("SELECT * FROM projects WHERE id = $1", identifier)
    if row is None:
        raise Problem(404, "not_found", "Project not found")
    return dict(row)


@app.get("/v1/tasks")
async def tasks(request: Request) -> dict[str, Any]:
    """List complete task representations using validated filters and bound SQL values."""
    filters, limit, after = pagination(request, {"project_id", "status", "priority", "loe", "q"})
    for name, choices in {
        "priority": ("P1", "P2", "P3"),
        "loe": ("XS", "S", "M", "L", "XL", "TBD"),
    }.items():
        if name in filters and filters[name] not in choices:
            invalid("Invalid " + name)
    statuses = filters["status"].split(",") if "status" in filters else None
    if statuses and any(status not in ("Now", "Next", "Backburner", "Done") for status in statuses):
        invalid("Invalid status")
    async with database(request, readonly=True) as db:
        ids = await db.fetch(
            "SELECT id FROM tasks WHERE "
            "($1::text IS NULL OR project_id = $1) AND "
            "($2::text IS NULL OR priority = $2) AND "
            "($3::text IS NULL OR loe = $3) AND "
            "($4::text[] IS NULL OR status = ANY($4)) AND "
            "($5::text IS NULL OR strpos(lower(id), lower($5)) > 0 OR strpos(lower(title), "
            "lower($5)) > 0) AND "
            "($6::text IS NULL OR id > $6) ORDER BY id LIMIT $7",
            filters.get("project_id"),
            filters.get("priority"),
            filters.get("loe"),
            statuses,
            filters.get("q"),
            after,
            limit + 1,
        )
        rows = [await task(db, r["id"]) for r in ids]
    return page(request, rows, limit, filters, "id")


@app.get("/v1/tasks/{identifier}")
async def get_task(request: Request, identifier: str) -> JSONResponse:
    """Return the current task and its strong revision ETag."""
    async with database(request, readonly=True) as db:
        value = await task(db, identifier)
    return JSONResponse(value, headers={"ETag": f'"{value["revision"]}"'})


@app.get("/v1/tasks/{identifier}/history")
async def history(request: Request, identifier: str) -> dict[str, Any]:
    """Return revision-ordered history with UTC timestamps and bounded pagination."""
    filters, limit, after = pagination(request, set())
    if after is not None and (type(after) is not int or not 1 <= after <= MAX_REVISION):
        invalid("Invalid history cursor")
    async with database(request, readonly=True) as db:
        await task(db, identifier)
        records = await db.fetch(
            "SELECT revision, at, action, origin, task FROM task_history "
            "WHERE task_id = $1 AND revision > $2 ORDER BY revision LIMIT $3",
            identifier,
            after or 0,
            limit + 1,
        )
        rows = [dict(r, at=r["at"].isoformat()) for r in records]
    return page(request, rows, limit, filters, "revision")


async def save_task(db: asyncpg.Connection, value: dict[str, Any]) -> None:
    """Persist task fields and collections, rejecting dependency cycles in the same transaction."""
    identifier = value["id"]
    await db.execute(
        "INSERT INTO tasks (id,project_id,title,description,loe,status,priority,revision,notes) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT (id) DO UPDATE SET "
        "title=EXCLUDED.title, description=EXCLUDED.description, loe=EXCLUDED.loe, "
        "status=EXCLUDED.status, priority=EXCLUDED.priority, "
        "revision=EXCLUDED.revision, notes=EXCLUDED.notes",
        identifier,
        value["project_id"],
        value["title"],
        value["description"],
        value["loe"],
        value["status"],
        value["priority"],
        value["revision"],
        value["notes"],
    )
    await db.execute("DELETE FROM task_sources WHERE task_id = $1", identifier)
    for position, source in enumerate(value["sources"]):
        await db.execute(
            "INSERT INTO task_sources VALUES ($1,$2,$3,$4)",
            identifier,
            position,
            source["label"],
            source["href"],
        )
    await db.execute("DELETE FROM task_dependencies WHERE task_id = $1", identifier)
    for dependency in value["dependencies"]:
        await db.execute("INSERT INTO task_dependencies VALUES ($1,$2)", identifier, dependency)
    cycle = await db.fetchrow(
        "WITH RECURSIVE reachable(id) AS (SELECT depends_on FROM task_dependencies WHERE "
        "task_id = $1 "
        "UNION SELECT d.depends_on FROM task_dependencies d JOIN reachable r ON d.task_id = r.id) "
        "SELECT 1 FROM reachable WHERE id = $1",
        identifier,
    )
    if cycle:
        raise Problem(422, "validation_error", "Dependency cycle")


async def read_body(request: Request) -> Any:
    """Parse JSON with a one-MiB streaming limit, including chunked requests."""
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        invalid("Supply JSON")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BODY:
            raise Problem(413, "invalid_request", "Request body exceeds 1 MiB")
        data.extend(chunk)
    try:
        return json.loads(data)
    except (ValueError, UnicodeError, RecursionError):
        invalid("Supply JSON")


async def write(request: Request, identifier: str | None = None) -> JSONResponse:
    """Commit an edit, history and replay record atomically under the database write lock."""
    try:
        key = UUID(request.headers.get("Idempotency-Key", ""))
    except ValueError:
        invalid("Supply an Idempotency-Key UUID")
    revision = None
    if identifier is not None:
        header = request.headers.get("If-Match")
        if header is None:
            raise Problem(428, "precondition_required", "Supply If-Match")
        if len(header) > 21 or not re.fullmatch(r'"[1-9][0-9]*"', header):
            invalid("Invalid If-Match")
        revision = int(header.strip('"'))
        if revision > MAX_REVISION:
            invalid("Invalid If-Match")
    raw = await read_body(request)
    model = CreateTask if identifier is None else PatchTask
    try:
        body = model.model_validate(raw).model_dump(exclude_unset=True)
    except ValidationError:
        raise Problem(422, "validation_error", "Invalid task values") from None
    async with database(request) as db:
        await db.execute("SELECT pg_advisory_xact_lock(927402)")
        replay = await db.fetchrow("SELECT * FROM idempotency_records WHERE key = $1", key)
        if replay:
            if (replay["method"], replay["path"], replay["request_body"], replay["if_match"]) != (
                request.method,
                request.url.path,
                body,
                revision,
            ):
                raise Problem(409, "idempotency_conflict", "Key already used")
            headers = {"ETag": replay["response_etag"]}
            if replay["response_location"]:
                headers["Location"] = replay["response_location"]
            return JSONResponse(
                replay["response_body"], status_code=replay["response_status"], headers=headers
            )
        creating = identifier is None
        if identifier is None:
            row = await db.fetchrow(
                "SELECT task_prefix FROM projects WHERE id = $1", body["project_id"]
            )
            if row is None:
                raise Problem(422, "validation_error", "Unknown project")
            prefix = row["task_prefix"]
            counter = await db.fetchval(
                "UPDATE task_prefixes SET last_suffix = last_suffix + 1 WHERE prefix = $1 "
                "RETURNING last_suffix",
                prefix,
            )
            identifier = f"{prefix}-{counter:02d}"
            value = CreateTask.model_validate(raw).model_dump()
            value.update(id=identifier, revision=1)
            changed = True
        else:
            value = await task(db, identifier)
            if value["revision"] != revision:
                raise Problem(
                    412, "stale_revision", "Task has changed", current_revision=value["revision"]
                )
            changed = any(value[k] != v for k, v in body.items())
            value.update(body)
            if changed:
                value["revision"] += 1
        if changed:
            await save_task(db, value)
            await db.execute(
                "INSERT INTO task_history (task_id, revision, action, origin, task) "
                "VALUES ($1,$2,$3,'api',$4)",
                identifier,
                value["revision"],
                "created" if creating else "updated",
                value,
            )
        status = 201 if creating else 200
        etag = f'"{value["revision"]}"'
        location = f"/v1/tasks/{identifier}" if creating else None
        await db.execute(
            "INSERT INTO idempotency_records VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)",
            key,
            request.method,
            request.url.path,
            body,
            revision,
            status,
            value,
            etag,
            location,
        )
    headers = {"ETag": etag}
    if location:
        headers["Location"] = location
    return JSONResponse(value, status_code=status, headers=headers)


@app.post("/v1/tasks")
async def create_task(request: Request) -> JSONResponse:
    """Create a task using the versioned write contract."""
    return await write(request)


@app.patch("/v1/tasks/{identifier}")
async def update_task(request: Request, identifier: str) -> JSONResponse:
    """Update one path-identified task using the versioned write contract."""
    return await write(request, identifier)
